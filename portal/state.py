"""Single writer, persistent deployment receipts and a bounded action journal."""

import json
import os
import secrets
import subprocess
import sys
import threading
import time
from copy import deepcopy
from typing import Literal

from pydantic import BaseModel, ConfigDict

from previews.__main__ import LOCAL, ROOT

from . import cluster, observe
from .access import Access
from .cluster import Spec


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["deploy", "update", "rollback", "delete", "drill", "connect", "disconnect"]
    name: str = ""
    project: str = "core"
    spec: Spec | None = None
    revision: str = ""


class Platform:
    def __init__(self, path=LOCAL / "platform.json"):
        self.path = path
        self.access = Access()
        self.lock = threading.RLock()
        self.audit = None
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
            "records": {}, "activity": []}
        self.view = {}
        self.active = None
        for entry in self.data["activity"]:
            if entry["status"] == "Running":
                entry.update(status="Interrupted", detail="Server restarted. Verify cluster state.")

    def persist(self):
        self.path.parent.mkdir(exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        temp.replace(self.path)

    def save(self, record):
        with self.lock:
            record.setdefault("project", self.active["project"] if self.active else "core")
            record["revision"] = secrets.token_hex(8)
            self.data["records"][record["name"]] = deepcopy(record)
            self.persist()
            self.wake.set()

    def poll(self):
        while not self.stop.is_set():
            self.wake.clear()
            with self.lock:
                rows = deepcopy(list(self.data["records"].values()))
            try:
                self.view = observe.snapshot(rows)
            except Exception:
                self.view = {"connected": False, "warnings": ["Snapshot failed. Retrying."]}
            self.wake.wait(10)

    def state(self):
        with self.lock:
            return {**self.view, "activity": deepcopy(self.data["activity"]),
                    "busy": bool(self.active), "links": self.access.links()}

    def submit(self, cmd, *, actor="owner", reviewer=None, preview=False):
        with self.lock:
            if self.active:
                raise ValueError("An operation is already running.")
            if not self.view.get("connected"):
                raise ValueError("Waiting for the local Kind cluster.")
            record = None
            target = cmd.spec
            if cmd.action == "drill":
                if cmd.name or target or cmd.revision:
                    raise ValueError("The drill always creates a new isolated namespace.")
            else:
                cluster.namespace(cmd.name)
                records = self.data["records"]
                record = deepcopy(records.get(cmd.name))
                if cmd.action == "deploy":
                    if record or len(records) >= 4:
                        raise ValueError("Name already used or four-environment limit reached.")
                elif (not record or record.get("project", "core") != cmd.project
                      or record["revision"] != cmd.revision):
                    raise ValueError("Environment missing or changed. Refresh the details.")
                if cmd.action in ("deploy", "update"):
                    if not target:
                        raise ValueError("A service configuration is required.")
                    cluster.manifests(cmd.name, target)
                elif target:
                    raise ValueError("This operation cannot accept a configuration.")
                if cmd.action == "rollback":
                    if not record.get("previous"):
                        raise ValueError("No previous verified configuration.")
                    target = Spec(**record["previous"])
            if preview:
                return target
            entry = {"id": secrets.token_hex(8), "action": cmd.action, "name": cmd.name,
                     "actor": actor, "reviewer": reviewer, "project": cmd.project,
                     "timestamp": time.time(), "status": "Running",
                     "target": target.model_dump() if target else None}
            self.data["activity"] = [entry, *self.data["activity"][:99]]
            self.persist()
            self.active = entry
            threading.Thread(target=self.execute, args=(entry, record, target), daemon=False).start()
            return entry["id"]

    def execute(self, entry, record, target):
        action, name = entry["action"], entry["name"]
        status, detail = "Failed", "Check the local cluster and service images."
        try:
            cluster.local_only()
            if action == "drill":
                env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
                subprocess.run([sys.executable, "-m", "reliability"], cwd=ROOT, check=True, env=env)
                detail = "Checkout recovered under load. See Reliability for the report."
            elif action == "connect":
                self.access.start(record)
                detail = "Local access enabled for 10 minutes."
            elif action == "disconnect":
                self.access.close(name)
                detail = "Local access stopped."
            elif action == "delete":
                self.access.close(name)
                cluster.remove(record)
                with self.lock:
                    del self.data["records"][name]
                detail = "Namespace removal confirmed."
            else:
                if action == "deploy":
                    cluster.create(name, target, self.save)
                else:
                    self.access.close(name)
                    cluster.change(record, target, self.save)
                detail = "Rollout and service health verified."
            status = "Succeeded"
        except (ValueError, TimeoutError) as exc:
            detail = str(exc)[:200]
        except (subprocess.SubprocessError, OSError):
            if action == "drill":
                detail = "Drill failed. Check the recovery report and the preloaded SRE image."
        finally:
            with self.lock:
                entry.update(status=status, detail=detail, finished=time.time())
                self.active = None
                if self.audit:
                    self.audit(entry["actor"], action + ".finished", entry["project"], name, status)
                self.persist()
                self.wake.set()
