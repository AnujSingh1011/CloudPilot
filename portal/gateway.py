"""The only HTTP boundary for portal operations and administrative controls."""

import json
import secrets
import sqlite3
import time
from typing import Annotated, Literal

from cryptography.fernet import InvalidToken
from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .security import REVIEW_SECONDS, Security, digest
from .state import Action

Slug = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{1,23}$")]
Passphrase = Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Input):
    name: Slug
    password: Passphrase
    code: SecretStr | None = None


class Team(Input):
    name: Slug


class Project(Team):
    team: Slug
    protected: bool = True
    cap: int = Field(ge=1, le=3, default=2)


class Invite(Team):
    team: Slug
    role: Literal["viewer", "developer", "reviewer"]


class Decision(Input):
    id: str = Field(pattern="^[0-9a-f]{16}$")
    approve: bool


class Vault(Input):
    project: Slug
    name: str = Field(pattern="^[A-Z][A-Z0-9_]{1,47}$")
    action: Literal["store", "reveal", "delete"]
    value: SecretStr | None = Field(default=None, max_length=4096)
    password: Passphrase | None = None


def permit(condition):
    if not condition:
        raise HTTPException(403, "Your role or project policy does not permit this action.")


def allowed_projects(db, actor):
    return db.rows("SELECT * FROM projects WHERE team=? OR ?='owner' ORDER BY name",
                   actor["team"], actor["role"])


def state(db, platform, actor):
    owner = actor["role"] == "owner"
    projects = allowed_projects(db, actor)
    scope = {project["name"] for project in projects}
    data = platform.state()
    envs = [e for e in data.get("environments", [])
            if e.get("protected") or e.get("project", "core") in scope]
    data["environments"] = envs
    data["activity"] = [e for e in data["activity"] if e.get("project", "core") in scope]
    data["links"] = {e["name"]: data["links"][e["name"]] for e in envs
                     if owner and e["name"] in data["links"]}
    db.db.execute("UPDATE approvals SET status='Expired' WHERE status='Pending' AND created<?",
                  (time.time()-REVIEW_SECONDS,))
    approvals = db.rows("SELECT * FROM approvals WHERE status='Pending' ORDER BY created DESC")
    data.update(identity={k: actor[k] for k in ("name", "team", "role")}, projects=projects,
                approvals=[{**a, "command": json.loads(a["command"])} for a in approvals
                           if a["project"] in scope and
                           (actor["role"] in ("owner", "reviewer") or a["actor"] == actor["name"])])
    if owner:
        data.update(teams=db.rows("SELECT name FROM teams ORDER BY name"),
                    users=db.rows("SELECT name,team,role,enabled,expires,password IS NOT NULL AS active "
                                  "FROM users ORDER BY name"),
                    vault=db.rows("SELECT project,name,version,updated FROM vault ORDER BY project,name"),
                    audit=db.rows("SELECT * FROM audit ORDER BY id DESC LIMIT 150"))
    else:
        data.pop("reports", None)
        data.pop("incidents", None)
    return data


def policy(db, platform, actor, cmd):
    project = next((p for p in allowed_projects(db, actor) if p["name"] == cmd.project), None)
    permit(project and actor["role"] in ("owner", "developer"))
    if cmd.action in ("drill", "connect", "disconnect"):
        permit(actor["role"] == "owner")
        if cmd.action == "drill":
            permit(cmd.project == "core")
    target = platform.submit(cmd, preview=True)
    if target and target.replicas > project["cap"]:
        raise HTTPException(403, f"Project limit is {project['cap']} replicas.")
    return project


def submit(db, platform, actor, cmd):
    project = policy(db, platform, actor, cmd)
    name = actor["name"]
    if cmd.action in ("deploy", "update", "rollback", "delete") and (
            project["protected"] or actor["role"] != "owner"):
        key = secrets.token_hex(8)
        previous = db.one("SELECT id FROM approvals WHERE status='Pending' AND actor=? AND command=? "
                          "AND created>=?", name, cmd.model_dump_json(), time.time()-REVIEW_SECONDS)
        if previous:
            raise ValueError("This change is already awaiting review.")
        db.db.execute("INSERT INTO approvals VALUES(?,?,?,?,?,?,'Pending',NULL)",
                      (key, name, actor["epoch"], cmd.project, cmd.model_dump_json(), time.time()))
        db.audit(name, "request." + cmd.action, cmd.project, cmd.name, "pending")
        return {"pending": key}
    db.audit(name, "start." + cmd.action, cmd.project, cmd.name)
    return {"id": platform.submit(cmd, actor=name)}


def review(db, platform, actor, decision):
    permit(actor["role"] in ("owner", "reviewer"))
    item = db.one("SELECT * FROM approvals WHERE id=? AND status='Pending'", decision.id)
    if not item or item["created"] < time.time()-REVIEW_SECONDS:
        raise ValueError("Request was completed or expired.")
    project, name = item["project"], actor["name"]
    permit(item["actor"] != name and project in {p["name"] for p in allowed_projects(db, actor)})
    cmd = Action.model_validate_json(item["command"])
    author = db.user(item["actor"])
    if decision.approve:
        permit(author and author["epoch"] == item["epoch"] and cmd.project == project)
        policy(db, platform, author, cmd)
    outcome = "Approved" if decision.approve else "Rejected"
    # Claim the immutable request before handing it to the worker. Never replay after restart.
    changed = db.db.execute("UPDATE approvals SET status=?,reviewer=? WHERE id=? AND status='Pending'",
                            (outcome, name, decision.id))
    if changed.rowcount != 1:
        raise ValueError("Request already handled.")
    db.audit(name, outcome.lower() + "." + cmd.action, project, cmd.name, "by " + item["actor"])
    if not decision.approve:
        return {"rejected": decision.id}
    return {"id": platform.submit(cmd, actor=item["actor"], reviewer=name)}


def install(app, platform):
    db = Security(platform.path.parent)
    platform.audit = db.audit
    app.state.security = db

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        # Never reflect passwords, invitation codes or secret values in a validation response.
        return JSONResponse({"detail": "Invalid input. Check the names and field limits."}, 422)

    def guarded(request, event, operation, *, owner=False):
        with platform.lock:
            auth = request.headers.get("authorization", "")
            actor = db.current(auth[7:] if auth.startswith("Bearer ") else "")
            try:
                permit(not owner or actor["role"] == "owner")
                return operation(actor)
            except HTTPException as exc:
                db.audit(actor["name"], event, outcome="denied")
                raise
            except (ValueError, sqlite3.IntegrityError, InvalidToken) as exc:
                db.audit(actor["name"], event, outcome="blocked")
                message = str(exc) if type(exc) is ValueError else "Check the record and its project."
                raise HTTPException(409, message) from None

    @app.get("/api/setup")
    def setup():
        with platform.lock:
            return {"configured": bool(db.user("owner"))}

    @app.post("/api/login")
    def login(body: Login):
        with platform.lock:
            try:
                token = db.login(body.name, body.password.get_secret_value(),
                                 body.code.get_secret_value() if body.code else None)
                return {"token": token}
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None

    @app.post("/api/logout")
    def logout(request: Request):
        def end(actor):
            db.sessions.pop(digest(request.headers["authorization"][7:]), None)
            if actor["role"] == "owner":
                platform.access.shutdown()
            db.audit(actor["name"], "logout")
            return {"ok": True}
        return guarded(request, "logout", end)

    @app.get("/api/platform")
    def snapshot(request: Request):
        return guarded(request, "snapshot", lambda actor: state(db, platform, actor))

    @app.post("/api/actions", status_code=202)
    def action(request: Request, cmd: Action):
        return guarded(request, cmd.action, lambda actor: submit(db, platform, actor, cmd))

    @app.post("/api/review")
    def decide(request: Request, body: Decision):
        return guarded(request, "review", lambda actor: review(db, platform, actor, body))

    @app.post("/api/teams")
    def teams(request: Request, body: Team):
        def add(actor):
            db.db.execute("INSERT INTO teams VALUES(?)", (body.name,))
            db.audit(actor["name"], "team.create", target=body.name)
            return {"ok": True}
        return guarded(request, "team.create", add, owner=True)

    @app.post("/api/projects")
    def projects(request: Request, body: Project):
        def add(actor):
            db.db.execute("INSERT INTO projects VALUES(?,?,?,?)",
                          (body.name, body.team, body.protected, body.cap))
            db.audit(actor["name"], "project.create", body.name, body.team)
            return {"ok": True}
        return guarded(request, "project.create", add, owner=True)

    @app.post("/api/invite")
    def invite(request: Request, body: Invite):
        return guarded(request, "invite", lambda actor: {
            "code": db.invite(body.name, body.team, body.role)}, owner=True)

    @app.post("/api/disable")
    def disable(request: Request, body: Team):
        return guarded(request, "disable", lambda actor: db.disable(body.name) or {"ok": True}, owner=True)

    @app.post("/api/vault")
    def vault(request: Request, body: Vault):
        def manage(actor):
            permit(body.project in {p["name"] for p in allowed_projects(db, actor)})
            return db.secret(body.project, body.name, body.action,
                             body.value.get_secret_value() if body.value else None,
                             body.password.get_secret_value() if body.password else None)
        return guarded(request, "vault", manage, owner=True)
