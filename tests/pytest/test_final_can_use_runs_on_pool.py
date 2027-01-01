"""The optional AWS path of build_final (tuna-os/ci decision 0004, wave 2)."""

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
BUILD = yaml.safe_load((WORKFLOWS / "build-multirunner.yml").read_text())
STEPS = BUILD["jobs"]["build_final"]["steps"]


def _step(name):
    return next(s for s in STEPS if s.get("name") == name)


AWS = "runs-on=7/runner=bst-amd64/image=ubuntu26-full-x64"


def _runner(event, runner, variable, arch="x86_64"):
    """Evaluate the `runs-on` expression with Python's `and`/`or`."""
    code = re.fullmatch(r"\$\{\{(.*)\}\}", BUILD["jobs"]["build_final"]["runs-on"].strip(), re.S)[1]
    code = re.sub(r"format\('([^']*)', github\.run_id\)", r"'\1'.format(7)", code)
    for name, value in {"github.event_name": event, "inputs.runner": runner, "vars.BST_RUNNER": variable,
                        "inputs.arch": arch}.items():
        code = code.replace(name, repr(value))
    code = code.replace("&&", " and ").replace("||", " or ")
    return eval(" ".join(code.split()), {"__builtins__": {}})


@pytest.mark.parametrize(
    ("event", "runner", "variable", "expected"),
    [
        ("schedule", "", "", "ubuntu-26.04"),
        ("schedule", "", "runs-on", AWS),
        ("workflow_dispatch", "default", "", "ubuntu-26.04"),
        ("workflow_dispatch", "default", "runs-on", AWS),
        ("workflow_dispatch", "hosted", "runs-on", "ubuntu-26.04"),
        ("workflow_dispatch", "runs-on", "", AWS),
    ],
)
def test_the_variable_or_a_dispatch_chooses_aws(event, runner, variable, expected):
    assert _runner(event, runner, variable) == expected


@pytest.mark.parametrize("runner", ["default", "hosted", "runs-on"])
def test_aarch64_always_builds_on_the_hosted_arm_runner(runner):
    """The AWS pool is x86_64."""
    assert _runner("workflow_dispatch", runner, "runs-on", "aarch64") == "ubuntu-26.04-arm"


def test_no_event_that_runs_a_pull_request():
    # PyYAML reads the bare `on:` key as boolean True.
    assert set(BUILD[True]) == {"schedule", "workflow_dispatch"}
    runner = BUILD[True]["workflow_dispatch"]["inputs"]["runner"]
    assert runner["default"] == "default"
    assert runner["options"] == ["default", "hosted", "runs-on"]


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
