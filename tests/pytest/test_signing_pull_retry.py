"""The registry pulls of secure_boot_sign and publish survive a short failure.

In run 52416711297 one failed 'Pull the unsigned image' step stopped the
nightly publish. The two step scripts run here against a fake sudo, podman and
sleep.
"""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load(
    (REPO / ".github" / "workflows" / "build-multirunner.yml").read_text()
)
DIGEST = "sha256:" + "a" * 64
STEPS = [
    ("secure_boot_sign", "Pull the unsigned image", "UNSIGNED_DIGEST"),
    ("publish", "Pull the signed image", "SIGNED_DIGEST"),
]

# `fail-<command>` holds the number of calls of that command that must fail.
FAKE_PODMAN = """#!/usr/bin/env bash
echo "$*" >> "$FAKE_DIR/calls"
[ "$1" = login ] && cat > /dev/null
left=$(cat "$FAKE_DIR/fail-$1" 2>/dev/null || echo 0)
if [ "$left" -gt 0 ]; then
  echo $((left - 1)) > "$FAKE_DIR/fail-$1"
  exit 125
fi
"""
FAKES = {
    "podman": FAKE_PODMAN,
    "sudo": '#!/usr/bin/env bash\nexec "$@"\n',
    "sleep": '#!/usr/bin/env bash\necho "$1" >> "$FAKE_DIR/sleeps"\n',
}


def run_step(tmp_path, job, name, digest_var, failures, digest=DIGEST):
    step = next(s for s in WORKFLOW["jobs"][job]["steps"] if s.get("name") == name)
    for command, body in FAKES.items():
        (tmp_path / command).write_text(body)
        (tmp_path / command).chmod(0o755)
    for command, count in failures.items():
        (tmp_path / f"fail-{command}").write_text(str(count))
    env = {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "FAKE_DIR": str(tmp_path),
        "GITHUB_TOKEN": "token",
        "GITHUB_ACTOR": "actor",
        "IMAGE_REGISTRY": "ghcr.io/tuna-os",
        "IMAGE_NAME": "xfce-linux",
        "STAGING_NAME": "staging",
        digest_var: digest,
    }
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    calls = tmp_path / "calls"
    sleeps = tmp_path / "sleeps"
    return (
        result,
        calls.read_text().splitlines() if calls.exists() else [],
        [int(s) for s in sleeps.read_text().split()] if sleeps.exists() else [],
    )


@pytest.mark.parametrize("command", ["pull", "login"])
@pytest.mark.parametrize("job,name,digest_var", STEPS)
def test_one_failure_is_retried(tmp_path, job, name, digest_var, command):
    result, calls, sleeps = run_step(tmp_path, job, name, digest_var, {command: 1})
    assert result.returncode == 0, result.stdout + result.stderr
    assert sum(c.startswith(f"{command} ") for c in calls) == 2
    assert len(sleeps) == 1
    assert calls[-1].startswith(f"tag ghcr.io/tuna-os/staging@{DIGEST} ")


@pytest.mark.parametrize("command", ["pull", "login"])
@pytest.mark.parametrize("job,name,digest_var", STEPS)
def test_permanent_failure_stops_the_step(tmp_path, job, name, digest_var, command):
    result, calls, sleeps = run_step(tmp_path, job, name, digest_var, {command: 99})
    assert result.returncode != 0
    assert "::error::" in result.stdout
    assert sum(c.startswith(f"{command} ") for c in calls) == 5
    assert not any(c.startswith("tag ") for c in calls)
    # A growing delay, and none after the last attempt.
    assert len(sleeps) == 4
    assert sleeps == sorted(set(sleeps))
    # Every pull names the digest, never a tag.
    assert all(c.endswith(f"@{DIGEST}") for c in calls if c.startswith("pull "))


@pytest.mark.parametrize("job,name,digest_var", STEPS)
def test_a_tag_is_refused(tmp_path, job, name, digest_var):
    result, calls, _ = run_step(tmp_path, job, name, digest_var, {}, digest="latest")
    assert result.returncode != 0
    assert not calls
