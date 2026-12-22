"""The optional AWS path of build_final (tuna-os/ci decision 0004, wave 2)."""

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
BUILD = yaml.safe_load((WORKFLOWS / "build-multirunner.yml").read_text())
STEPS = BUILD["jobs"]["build_final"]["steps"]


def _step(name):
    return next(s for s in STEPS if s.get("name") == name)


def test_hosted_is_the_default():
    # PyYAML reads the bare `on:` key as boolean True.
    runner = BUILD[True]["workflow_dispatch"]["inputs"]["runner"]
    assert runner["default"] == "hosted"
    assert runner["options"] == ["hosted", "runs-on"]


def test_only_a_dispatch_that_asks_reaches_aws():
    assert BUILD["jobs"]["build_final"]["runs-on"] == (
        "${{ github.event_name == 'workflow_dispatch' && inputs.runner == 'runs-on' "
        "&& format('runs-on={0}/runner=bst-amd64/image=ubuntu26-full-x64', github.run_id) || 'ubuntu-26.04' }}"
    )
    assert set(BUILD[True]) == {"schedule", "workflow_dispatch"}


def test_no_other_job_can_reach_aws():
    """The Secure Boot key and the signing identity stay on hosted runners."""
    others = {k: v.get("runs-on", "") for k, v in BUILD["jobs"].items() if k != "build_final"}
    assert not [k for k, v in others.items() if "runs-on=" in v]


def test_the_builder_count_reaches_both_builds():
    assert _step("Prepare the AWS runner")["if"] == "runner.environment == 'self-hosted'"
    for name in ("Build Final Target", "Build variant layers"):
        assert _step(name)["env"]["BST_FLAGS"].endswith("${{ steps.aws_runner.outputs.bst_flags }}")


def test_the_machine_is_defined_in_tuna_os_ci_only():
    """A runner of the same name here would silently replace the shared one."""
    assert not (REPO / ".github" / "runs-on.yml").exists()
