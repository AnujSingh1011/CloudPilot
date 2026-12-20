"""Read-only post-deployment verification. Requires both localhost forwards."""

import json
import subprocess
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def get_json(url, body=None):
    request = Request(url, headers={"Content-Type": "application/json"})
    if body:
        request.data = json.dumps(body).encode()
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def kubectl(*args):
    command = ["kubectl", "--kubeconfig", str(ROOT / ".local/kubeconfig"),
               "--context", "kind-cloudpilot", "-n", "cloudpilot", "get", *args, "-o", "json"]
    return json.loads(subprocess.check_output(command, timeout=10))


def main():
    status = kubectl("rollout", "checkout")["status"]
    assert status["phase"] == "Healthy", status["phase"]
    assert status["readyReplicas"] == 4
    assert status["currentPodHash"] == status["stableRS"]
    query = urlencode({"query": 'sum(up{job="checkout"})'})
    up = get_json("http://127.0.0.1:9095/api/v1/query?" + query)
    assert float(up["data"]["result"][0]["value"][1]) == 4, up
    quote = get_json("http://127.0.0.1:8780/quote", {"sku": "notebook", "quantity": 2})
    assert quote["total_paise"] == 25000 and quote["revision"] == status["stableRS"], quote
    traffic = get_json("http://127.0.0.1:8780/traffic")
    assert traffic["requests"] >= 100 and traffic["errors"] == 0, traffic["pods"]
    assert traffic["time"] - traffic["recent"][0]["at"] < 3
    print(json.dumps({"revision": status["stableRS"], "replicas": status["readyReplicas"],
                      "requests": traffic["requests"], "errors": traffic["errors"],
                      "quote": quote, "pods": traffic["pods"]}, indent=2))


if __name__ == "__main__":
    main()
