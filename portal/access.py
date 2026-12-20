"""Short-lived loopback access to a verified portal service."""

import queue
import re
import subprocess
import threading
import time

from previews.__main__ import KUBECTL, ROOT
from . import cluster


class Access:
    def __init__(self):
        self.lock = threading.RLock()
        self.sessions = {}

    def links(self):
        with self.lock:
            return {name: link for name, (proc, link) in self.sessions.items()
                    if proc.poll() is None and time.time() < link["expires"]}

    def close(self, name, expected=None):
        with self.lock:
            if name in self.sessions:
                proc, _ = self.sessions[name]
                if expected is not None and expected is not proc:
                    return
                del self.sessions[name]
                if proc.poll() is None:
                    proc.terminate()

    def shutdown(self):
        with self.lock:
            for name in list(self.sessions):
                self.close(name)

    def start(self, record):
        name = record["name"]
        cluster.owned(record)
        cluster.deployment(record)
        if not record["verified"]:
            raise ValueError("Requires a verified deployment.")
        self.close(name)
        proc = subprocess.Popen(
            [*KUBECTL, "-n", cluster.namespace(name), "port-forward", "--address",
             "127.0.0.1", "service/workload", ":80"],
            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ready = queue.Queue()

        def drain():
            with proc.stdout:
                for line in proc.stdout:
                    match = re.match(r"Forwarding from 127[.]0[.]0[.]1:([0-9]+) ->", line)
                    if match:
                        ready.put(int(match[1]))
            ready.put(None)

        threading.Thread(target=drain, daemon=True).start()
        try:
            port = ready.get(timeout=15)
            if not port:
                raise ValueError("The service is unavailable. Check readiness.")
            route = "/" if record["spec"]["version"] == "local" else "/docs"
            link = {"url": f"http://127.0.0.1:{port}{route}", "expires": time.time() + 600}
            with self.lock:
                self.sessions[name] = (proc, link)
            timer = threading.Timer(600, self.close, args=(name, proc))
            timer.daemon = True
            timer.start()
        except (queue.Empty, ValueError) as exc:
            if proc.poll() is None:
                proc.terminate()
            raise ValueError("Failed to open local access. Check service readiness.") from exc
