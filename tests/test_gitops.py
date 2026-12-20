import pytest
import yaml

from gitops.render import render

SHA = "a" * 40
DIGEST = "@sha256:" + "b" * 64


@pytest.mark.parametrize("remote", [True, False])
def test_release_pins_both_workloads(tmp_path, remote):
    repository = "ghcr.io/owner/cloudpilot-checkout" if remote else "docker.io/library/cloudpilot-checkout"
    render(repository + DIGEST, SHA, tmp_path)
    for name, kind in (("checkout", "Rollout"), ("traffic", "Deployment")):
        manifests = yaml.safe_load_all((tmp_path / f"{name}.yaml").read_text())
        obj, = [doc for doc in manifests if doc["kind"] == kind]
        assert obj["metadata"]["annotations"]["cloudpilot.dev/source"] == SHA
        pod = obj["spec"]["template"]["spec"]
        assert pod["containers"][0]["image"] == repository + DIGEST
        assert pod["containers"][0]["imagePullPolicy"] == ("IfNotPresent" if remote else "Never")
        if remote:
            assert pod["imagePullSecrets"] == [{"name": "ghcr-cloudpilot"}]
        else:
            assert "imagePullSecrets" not in pod


@pytest.mark.parametrize("image,commit", [
    ("ghcr.io/owner/cloudpilot-checkout:latest", SHA),
    ("ghcr.io/owner/cloudpilot-checkout" + DIGEST, "master"),
    ("other.example/owner/cloudpilot-checkout" + DIGEST, SHA),
])
def test_reject_mutable_or_unknown_sources(tmp_path, image, commit):
    with pytest.raises(ValueError):
        render(image, commit, tmp_path)


def test_project_scopes_access_to_local_namespace():
    with open("gitops/application.yaml", encoding="utf-8") as stream:
        project, application = yaml.safe_load_all(stream)
    policy = project["spec"]
    spec = application["spec"]
    assert policy["destinations"] == [spec["destination"]]
    assert spec["destination"]["namespace"] == "cloudpilot"
    assert policy["clusterResourceWhitelist"] == []
    assert policy["sourceRepos"] == [spec["source"]["repoURL"]]
    assert spec["source"]["targetRevision"] == "cloudpilot-deploy"
    assert spec["syncPolicy"]["automated"]["selfHeal"] is True
