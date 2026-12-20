from pathlib import Path

import yaml


def test_local_service_routes_to_one_unprivileged_lab():
    deployment, service = yaml.safe_load_all(Path("deploy/local.yaml").read_text())
    spec = deployment["spec"]
    template = spec["template"]
    labels = template["metadata"]["labels"]
    assert labels == spec["selector"]["matchLabels"] == service["spec"]["selector"]
    assert service["spec"]["type"] == "ClusterIP"
    assert spec["replicas"] == 1  # Lab state belongs to one process.
    pod = template["spec"]
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"]
    container = pod["containers"][0]
    port = container["ports"][0]
    assert service["spec"]["ports"][0]["targetPort"] == port["name"]
    assert port["containerPort"] == 8765
    for probe in ("readinessProbe", "livenessProbe"):
        assert container[probe]["httpGet"] == {"path": "/healthz", "port": port["name"]}
