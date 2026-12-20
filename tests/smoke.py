"""Run against a fresh, private test instance only. Creates two lab releases."""

import json
import time
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8765"


def api(path, body=None):
    request = Request(BASE + path, headers={"Content-Type": "application/json"})
    if body is not None:
        request.data = json.dumps(body).encode()
    with urlopen(request, timeout=4) as response:
        return json.load(response)


def check_release(scenario, expected):
    started = api("/api/releases", {"scenario": scenario})
    version = started["active"]["version"]
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        state = api("/api/state")
        if state["active"] is None:
            record = state["history"][0]
            assert record["version"] == version
            assert record["status"] == expected
            stable = version if expected == "Promoted" else started["stable"]
            assert state["stable"] == stable
            print(version, expected, "stable =", stable)
            return
        time.sleep(1)
    raise TimeoutError(f"{version} did not finish")


if __name__ == "__main__":
    check_release("healthy", "Promoted")
    check_release("faulty", "Rolled back")
