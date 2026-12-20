"""Local identity, policy storage and audit. Serialize access with Platform.lock."""

import hashlib
import json
import os
import secrets
import sqlite3
import time
from collections import deque
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet
from fastapi import HTTPException

HASHER = PasswordHasher()
SESSION_SECONDS = 8 * 3600
INVITE_SECONDS = 900
REVIEW_SECONDS = 1800
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS teams(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS projects(
 name TEXT PRIMARY KEY, team TEXT REFERENCES teams(name), protected INTEGER, cap INTEGER);
CREATE TABLE IF NOT EXISTS users(
 name TEXT PRIMARY KEY, team TEXT REFERENCES teams(name), role TEXT, password TEXT,
 invite TEXT, expires REAL, enabled INTEGER DEFAULT 1, epoch INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS approvals(
 id TEXT PRIMARY KEY, actor TEXT, epoch INTEGER, project TEXT, command TEXT,
 created REAL, status TEXT, reviewer TEXT);
CREATE TABLE IF NOT EXISTS vault(
 project TEXT REFERENCES projects(name), name TEXT, version INTEGER, updated REAL,
 payload BLOB, PRIMARY KEY(project,name));
CREATE TABLE IF NOT EXISTS audit(
 id INTEGER PRIMARY KEY, timestamp REAL, actor TEXT, event TEXT,
 project TEXT, target TEXT, outcome TEXT);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
 BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
 BEGIN SELECT RAISE(ABORT,'append only'); END;
INSERT OR IGNORE INTO teams VALUES ('platform');
INSERT OR IGNORE INTO projects VALUES ('core','platform',0,3);
"""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def check_password(value):
    if not 15 <= len(value) <= 128 or not value.strip():
        raise ValueError("Use a passphrase of 15 to 128 characters.")


def vault_key(directory, existing):
    """Use current-user DPAPI on Windows. POSIX key files are owner-only."""
    windows = os.name == "nt"
    if windows:
        import win32crypt
    path = directory / ("vault.dpapi" if windows else "vault.key")
    if not path.exists():
        if existing:
            raise ValueError("Vault key missing. Restore the original key.")
        key = Fernet.generate_key()
        blob = win32crypt.CryptProtectData(key, "CloudPilot", None, None, None, 1) if windows else key
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(blob)
    if not windows and path.stat().st_mode & 0o077:
        raise ValueError("Require mode 0600 on vault.key")
    blob = path.read_bytes()
    return win32crypt.CryptUnprotectData(blob, None, None, None, 1)[1] if windows else blob


class Security:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(exist_ok=True, parents=True, mode=0o700)
        self.db = sqlite3.connect(self.directory / "security.sqlite3", check_same_thread=False,
                                  isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.sessions = {}
        self.failures = deque()
        self.dummy = HASHER.hash(secrets.token_urlsafe(32))

    def one(self, query, *args):
        row = self.db.execute(query, args).fetchone()
        return dict(row) if row else None

    def rows(self, query, *args):
        return [dict(r) for r in self.db.execute(query, args)]

    def audit(self, actor, event, project="", target="", outcome="ok"):
        self.db.execute("INSERT INTO audit VALUES(NULL,?,?,?,?,?,?)",
                        (time.time(), actor, event, project, target, outcome))

    def owner(self, password):
        check_password(password)
        self.db.execute("""INSERT INTO users(name,team,role,password) VALUES('owner','platform','owner',?)
            ON CONFLICT(name) DO UPDATE SET password=excluded.password, epoch=epoch+1""",
                        (HASHER.hash(password),))
        self.audit("owner", "owner.password")

    def user(self, name):
        return self.one("SELECT name,team,role,epoch FROM users WHERE name=? AND enabled=1 "
                        "AND password IS NOT NULL", name)

    def invite(self, name, team, role):
        if self.one("SELECT name FROM users WHERE name=? AND enabled=1 AND password IS NOT NULL", name):
            raise ValueError("Disable the active account before reissuing access.")
        code = secrets.token_urlsafe(24)
        self.db.execute("""INSERT INTO users(name,team,role,invite,expires) VALUES(?,?,?,?,?)
            ON CONFLICT(name) DO UPDATE SET team=excluded.team,role=excluded.role,password=NULL,
            invite=excluded.invite,expires=excluded.expires,enabled=1,epoch=epoch+1""",
                        (name, team, role, digest(code), time.time() + INVITE_SECONDS))
        self.audit("owner", "invite." + role, team, name)
        return code

    def disable(self, name):
        if name == "owner":
            raise ValueError("Cannot disable the local owner.")
        result = self.db.execute("UPDATE users SET enabled=0,epoch=epoch+1,invite=NULL "
                                 "WHERE name=? AND enabled=1", (name,))
        if not result.rowcount:
            raise ValueError("No active account.")
        self.db.execute("UPDATE approvals SET status='Revoked' WHERE actor=? AND status='Pending'", (name,))
        self.audit("owner", "account.disable", target=name)

    def authenticate(self, name, password, code=None):
        now = time.time()
        while self.failures and self.failures[0] < now-60:
            self.failures.popleft()
        if len(self.failures) >= 10:
            raise HTTPException(429, "Too many attempts. Try again in one minute.")
        row = self.one("SELECT * FROM users WHERE name=? AND enabled=1", name)
        if (code and row and row["invite"] and row["expires"] > now
                and secrets.compare_digest(row["invite"], digest(code))):
            check_password(password)
            self.db.execute("UPDATE users SET password=?,invite=NULL,expires=NULL WHERE name=?",
                            (HASHER.hash(password), name))
            self.audit(name, "account.activate")
        else:
            try:
                HASHER.verify(row and row["password"] or self.dummy, password)
                if code or not row or not row["password"]:
                    raise VerifyMismatchError
            except VerifyMismatchError:
                self.failures.append(now)
                self.audit("anonymous", "login", outcome="denied")
                raise HTTPException(401, "Invalid credentials or expired invitation.") from None
        return self.user(name)

    def login(self, name, password, code=None):
        user = self.authenticate(name, password, code)
        token = secrets.token_urlsafe(32)
        now = time.time()
        self.sessions = {k: v for k, v in self.sessions.items() if v[2] > now and v[0] != name}
        self.sessions[digest(token)] = (name, user["epoch"], now + SESSION_SECONDS)
        self.audit(name, "login")
        return token

    def current(self, token):
        session = self.sessions.get(digest(token))
        if session and session[2] > time.time():
            user = self.user(session[0])
            if user and user["epoch"] == session[1]:
                return user
        raise HTTPException(401, "Sign in to CloudPilot.")

    def secret(self, project, name, action, value, password):
        row = self.one("SELECT * FROM vault WHERE project=? AND name=?", project, name)
        if action == "delete":
            if not row:
                raise ValueError("Unknown secret.")
            self.db.execute("DELETE FROM vault WHERE project=? AND name=?", (project, name))
        else:
            cipher = Fernet(vault_key(self.directory, self.one("SELECT 1 FROM vault LIMIT 1")))
            if action == "reveal":
                if not row:
                    raise ValueError("Unknown secret.")
                self.authenticate("owner", password or "")
                saved = json.loads(cipher.decrypt(row["payload"]))
                if saved[:3] != [project, name, row["version"]]:
                    raise ValueError("Vault record mismatch.")
                self.audit("owner", "secret.reveal", project, name)
                return {"value": saved[3]}
            if action != "store" or not value:
                raise ValueError("Provide a value to store.")
            version = row["version"]+1 if row else 1
            payload = cipher.encrypt(json.dumps([project, name, version, value]).encode())
            self.db.execute("INSERT OR REPLACE INTO vault VALUES(?,?,?,?,?)",
                            (project, name, version, time.time(), payload))
        self.audit("owner", "secret." + action, project, name)
        return {"ok": True}
