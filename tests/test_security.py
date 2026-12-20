import json
import secrets
import sqlite3
from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient

from portal.__main__ import HOST, create_app
from portal.security import digest
from portal.state import Platform

ORIGIN = "http://" + HOST
BASE = {"Origin": ORIGIN, "X-CloudPilot": "portal"}


@pytest.fixture
async def api(tmp_path):
    platform = Platform(tmp_path / "platform.json")
    platform.view = {"connected": True, "environments": [
        {"name": "cloudpilot", "protected": True}, {"name": "staging"},
        {"name": "demo", "project": "shop"}]}
    app = create_app(platform)
    db = app.state.security
    password = secrets.token_urlsafe(24)
    db.owner(password)
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as client:
        async def send(route, headers=None, **body):
            if route == "platform":
                return await client.get("/api/platform", headers=headers or BASE)
            return await client.post("/api/" + route, headers=headers or BASE, json=body)

        async def login(name, role=None, team="commerce"):
            if role:
                invitation = await send("invite", owner, name=name, team=team, role=role)
                code = invitation.json()["code"]
            else:
                code = None
            response = await send("login", name=name, password=password, code=code)
            assert response.status_code == 200
            return {**BASE, "Authorization": "Bearer " + response.json()["token"]}

        owner = await login("owner")
        assert (await send("teams", owner, name="commerce")).status_code == 200
        assert (await send("projects", owner, name="shop", team="commerce")).status_code == 200
        yield send, login, owner, platform, db, password
    db.db.close()


def deployment(project="shop"):
    return dict(action="deploy", name="test-env", project=project,
                spec=dict(version="v1", replicas=1))


pytestmark = pytest.mark.anyio


async def test_sign_in_rotation_expiration_and_logout(api):
    send, login, owner, _, db, password = api
    assert (await send("platform")).status_code == 401
    assert (await send("actions", **deployment())).status_code == 401
    assert (await send("login", name="owner", password="invalid")).status_code == 401
    assert password not in db.one("SELECT password FROM users WHERE name='owner'")["password"]
    new = await login("owner")
    assert (await send("platform", owner)).status_code == 401
    assert (await send("logout", new)).status_code == 200
    assert (await send("platform", new)).status_code == 401
    new = await login("owner")
    key = digest(new["Authorization"][7:])
    db.sessions[key] = ("owner", 1, 0)
    assert (await send("platform", new)).status_code == 401
    assert (await send("platform", await login("owner"))).status_code == 200


async def test_activation_is_single_use_and_revocation_is_immediate(api):
    send, _, owner, _, db, password = api
    code = (await send("invite", owner, name="dana", team="commerce", role="viewer")).json()["code"]
    assert db.one("SELECT invite FROM users WHERE name='dana'")["invite"] != code
    response = await send("login", name="dana", password=password, code=code)
    assert response.status_code == 200
    assert (await send("login", name="dana", password=password, code=code)).status_code == 401
    user = {**BASE, "Authorization": "Bearer " + response.json()["token"]}
    assert (await send("platform", user)).status_code == 200
    assert (await send("disable", owner, name="dana")).status_code == 200
    assert (await send("platform", user)).status_code == 401
    assert (await send("disable", owner, name="owner")).status_code == 409


async def test_role_scope_and_denied_actions(api):
    send, login, owner, _, db, _ = api
    viewer = await login("reader", "viewer")
    state = (await send("platform", viewer)).json()
    assert [row["name"] for row in state["environments"]] == ["cloudpilot", "demo"]
    assert not {"reports", "incidents", "users", "vault", "audit", "token"} & state.keys()
    assert (await send("actions", viewer, **deployment())).status_code == 403
    assert (await send("teams", viewer, name="rogue")).status_code == 403
    dev = await login("builder", "developer")
    assert (await send("actions", dev, **deployment("core"))).status_code == 403
    assert (await send("actions", dev, action="drill")).status_code == 403
    assert (await send("actions", dev, action="connect", name="demo", project="shop")).status_code == 403
    excessive = deployment()
    excessive["spec"]["replicas"] = 3
    assert (await send("actions", owner, **excessive)).status_code == 403
    assert len(db.rows("SELECT * FROM audit WHERE outcome='denied'")) >= 6


async def test_independent_approval_is_scoped_single_use_and_immutable(api, monkeypatch):
    send, login, owner, platform, db, _ = api
    reviewer = await login("reviewer", "reviewer")
    other = await login("outside", "reviewer", "platform")
    fake = Mock()
    monkeypatch.setattr(platform, "execute", fake)
    monkeypatch.setattr("threading.Thread.start", lambda t: t.run())
    pending = (await send("actions", owner, **deployment())).json()["pending"]
    fake.assert_not_called()
    decision = dict(id=pending, approve=True)
    assert (await send("review", owner, **decision)).status_code == 403
    assert (await send("review", other, **decision)).status_code == 403
    assert (await send("review", reviewer, **decision, spec={"version": "v2"})).status_code == 422
    assert (await send("review", reviewer, **decision)).status_code == 200
    assert (await send("review", reviewer, **decision)).status_code == 409
    fake.assert_called_once()
    entry, _, target = fake.call_args.args
    assert (entry["actor"], entry["reviewer"], target.version) == ("owner", "reviewer", "v1")
    assert db.one("SELECT status FROM approvals")["status"] == "Approved"


async def test_expired_stale_rejected_and_revoked_changes_never_execute(api, monkeypatch):
    send, login, owner, platform, db, _ = api
    dev = await login("builder", "developer")
    fake = Mock()
    monkeypatch.setattr(platform, "execute", fake)
    for scenario in ("expired", "rejected", "stale", "revoked"):
        pending = (await send("actions", dev, **deployment())).json()["pending"]
        if scenario == "expired":
            db.db.execute("UPDATE approvals SET created=0 WHERE id=?", (pending,))
        if scenario == "rejected":
            assert (await send("review", owner, id=pending, approve=False)).status_code == 200
        if scenario == "stale":
            platform.data["records"]["test-env"] = {"project": "shop"}
        if scenario == "revoked":
            await send("disable", owner, name="builder")
        assert (await send("review", owner, id=pending, approve=True)).status_code == 409
        if scenario == "stale":
            platform.data["records"].clear()
            await send("review", owner, id=pending, approve=False)
    fake.assert_not_called()


async def test_vault_rotation_and_redaction(api):
    send, login, owner, platform, db, password = api
    dev = await login("writer", "developer")
    secret = secrets.token_urlsafe(32)
    fields = dict(project="shop", name="LAB_TOKEN")
    assert (await send("vault", dev, **fields, action="store", value=secret)).status_code == 403
    assert (await send("vault", owner, **fields, action="store", value=secret)).status_code == 200
    assert secret not in (await send("platform", owner)).text
    assert secret not in (await send("vault", owner, **fields, action="bad", value=secret)).text
    assert secret.encode() not in (platform.path.parent / "security.sqlite3").read_bytes()
    assert (await send("vault", owner, **fields, action="reveal", password="wrong")).status_code == 401
    assert (await send("vault", owner, **fields, action="reveal", password=password)).json()["value"] == secret
    await send("vault", owner, **fields, action="store", value=secrets.token_urlsafe(24))
    assert db.one("SELECT version FROM vault")["version"] == 2
    assert (await send("vault", owner, **fields, action="delete")).status_code == 200
    assert not db.rows("SELECT * FROM vault")
    assert secret not in json.dumps(db.rows("SELECT * FROM audit"))
    with pytest.raises(sqlite3.IntegrityError):
        db.db.execute("DELETE FROM audit")


async def test_expired_invitation_and_replacement(api):
    send, _, owner, _, db, password = api
    invite = dict(name="dana", team="commerce", role="viewer")
    original = (await send("invite", owner, **invite)).json()["code"]
    db.db.execute("UPDATE users SET expires=0 WHERE name='dana'")
    assert (await send("login", name="dana", password=password, code=original)).status_code == 401
    fresh = (await send("invite", owner, **invite)).json()["code"]
    assert (await send("login", name="dana", password=password, code=original)).status_code == 401
    assert (await send("login", name="dana", password=password, code=fresh)).status_code == 200


async def test_standard_project_owner_and_developer_differ(api, monkeypatch):
    send, login, owner, platform, _, _ = api
    dev = await login("engineer", "developer", "platform")
    fake = Mock()
    monkeypatch.setattr(platform, "execute", fake)
    monkeypatch.setattr("threading.Thread.start", lambda t: t.run())
    assert "pending" in (await send("actions", dev, **deployment("core"))).json()
    fake.assert_not_called()
    direct = {**deployment("core"), "name": "another"}
    assert "id" in (await send("actions", owner, **direct)).json()
    fake.assert_called_once()


async def test_throttle_and_owner_reset(api):
    send, _, owner, _, db, _ = api
    db.owner(secrets.token_urlsafe(24))
    assert (await send("platform", owner)).status_code == 401
    for _ in range(10):
        assert (await send("login", name="nobody", password="invalid")).status_code == 401
    assert (await send("login", name="nobody", password="invalid")).status_code == 429
