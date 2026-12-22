"""capture-screenshots.yml must install via plain-test-qemu, not bcvk (#425).

Source inspection, plus runs of the image selection and publish scripts.
"""

import base64
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WF = (REPO / ".github/workflows/capture-screenshots.yml").read_text()
DOC = yaml.safe_load(WF)
JOBS = DOC["jobs"]
JUST = (REPO / "just/disk-image.just").read_text()

m = re.search(r"^generate-bootable-image-bcvk[^\n]*:\n((?:[ \t]+.*\n?|\n)+)", JUST, re.M)
assert m, "generate-bootable-image-bcvk recipe not found"
RECIPE = m.group(1)


def test_workflow_uses_plain_install_not_bcvk():
    assert "plain-test-qemu xfce-linux stable" in WF
    assert "iso-sd-boot" in WF
    assert "bcvk" not in WF
    assert not re.search(r"just generate-bootable-image(\s|$)", WF)


def test_workflow_stops_qemu_before_capture():
    assert WF.index("Make /dev/kvm usable") < WF.index("just output_dir=output plain-test-qemu")
    assert WF.index("just output_dir=output plain-test-qemu") < WF.index("xfce-linux-qemu-plain-installed.sock")
    assert WF.index("xfce-linux-qemu-plain-installed.sock") < WF.index("python3 -I scripts/capture-screenshots.py")


def _step(job, name):
    return next(s for s in JOBS[job]["steps"] if s.get("name") == name)


def test_only_publish_pictures_can_write():
    assert DOC["permissions"] == {"contents": "read", "packages": "read"}
    assert JOBS["capture"].get("permissions", DOC["permissions"]) == DOC["permissions"]
    assert JOBS["publish-pictures"]["permissions"] == {"contents": "write"}
    for name, job in JOBS.items():
        if name != "publish-pictures":
            assert "write" not in str(job.get("permissions", "")), name


def test_publish_pictures_runs_no_repository_code():
    job = JOBS["publish-pictures"]
    assert job["needs"] == "capture"
    uses = [s["uses"] for s in job["steps"] if "uses" in s]
    assert len(uses) == 1 and uses[0].startswith("actions/download-artifact@"), uses
    script = "\n".join(s.get("run", "") for s in job["steps"])
    assert "scripts/" not in script and "git clone" not in script
    assert "ci-screenshots" in script and "--method PUT" in script


def test_pictures_are_published_when_capture_fails():
    # The capture job fails if xfce4-terminal does not start, but the Thunar
    # picture and the facts must still reach the branch. Without a status
    # function, GitHub skips a job whose `needs` failed.
    assert "!cancelled()" in JOBS["publish-pictures"]["if"]
    assert _step("capture", "Upload screenshots")["if"] == "always()"


def test_only_main_publishes():
    # workflow_dispatch can select any branch. The write token and the public
    # branch are for a run of the reviewed workflow only. Compare the whole
    # expression, so that no `||` can widen it.
    assert JOBS["publish-pictures"]["if"] == "${{ !cancelled() && github.ref == 'refs/heads/main' }}"
    # The capture itself still works on a branch.
    assert "if" not in JOBS["capture"]
    # Dispatch only: no event that lets another repository start the job.
    assert list(DOC[True]) == ["workflow_dispatch"]


def test_the_write_token_reaches_one_step():
    steps = JOBS["publish-pictures"]["steps"]
    assert "env" not in DOC and "env" not in JOBS["publish-pictures"]
    readers = [s["name"] for s in steps if "secrets." in str(s) or "github.token" in str(s)]
    assert readers == ["Commit the pictures to ci-screenshots"]


def test_workflow_uploads_serial_logs():
    assert "xfce-linux-qemu-plain-*-serial.log" in _step("capture", "Upload serial logs")["with"]["path"]


def test_image_input_selects_the_payload():
    # PyYAML reads the key `on` as True.
    image = DOC[True]["workflow_dispatch"]["inputs"]["image"]
    assert image["type"] == "choice"
    assert image["options"] == ["brussels", "brussels-retro"]
    assert image["default"] == "brussels"
    assert "inputs.image" in DOC["concurrency"]["group"]
    for job in JOBS.values():
        for step in job["steps"]:
            assert "inputs." not in step.get("run", ""), step.get("name")
    assert WF.index("- name: Select the image to install") < WF.index("- name: Build debug ISO")


def _select_image(tmp_path, image):
    (tmp_path / "xfce-linux").mkdir()
    ref = tmp_path / "xfce-linux/payload_ref"
    ref.write_text("unchanged\n")
    run = subprocess.run(
        ["bash", "-e", "-c", _step("capture", "Select the image to install")["run"]],
        cwd=tmp_path, env={**os.environ, "IMAGE": image}, capture_output=True, text=True,
    )
    return run.returncode, ref.read_text().strip()


@pytest.mark.parametrize("image", ["brussels", "brussels-retro"])
def test_select_image_writes_the_payload_ref(tmp_path, image):
    assert _select_image(tmp_path, image) == (0, f"ghcr.io/tuna-os/{image}:latest")


def test_select_image_refuses_other_names(tmp_path):
    code, ref = _select_image(tmp_path, "other")
    assert code != 0 and ref == "unchanged"


# CALLS holds the commits on the branch. FLAKY is "conflict" (another writer
# moved the branch) or "lost" (committed, but the reply was an error), and hits
# the first two PUTs of each file.
FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
if "PUT" not in args:
    path = args[1].split("?")[0]
    if any(json.loads(line)[0] == path for line in open(os.environ["CALLS"])):
        print("sha-on-branch")
        sys.exit(0)
    # gh prints the error body on stdout for a file that does not exist.
    print('{"message": "Not Found"}')
    sys.exit(1)
path = next(a for a in args if a.startswith("/repos/"))
if os.environ["FAIL"] in path:
    sys.exit("HTTP 409")
body = json.load(sys.stdin)
tries = os.environ["CALLS"] + "-" + os.path.basename(path)
with open(tries, "a") as f:
    f.write("x")
flaky = os.environ["FLAKY"] if os.path.getsize(tries) <= 2 else ""
if flaky == "conflict":
    sys.exit("HTTP 409")
with open(os.environ["CALLS"], "a") as calls:
    calls.write(json.dumps([path, body]) + "\\n")
if flaky == "lost":
    sys.exit("HTTP 502")
"""


def _publish(tmp_path, files, fail="no-failure", flaky=""):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "gh").write_text(FAKE_GH)
    (bindir / "gh").chmod(0o755)
    (bindir / "sleep").write_text("#!/bin/sh\n")
    (bindir / "sleep").chmod(0o755)
    shots = tmp_path / "shots"
    shots.mkdir()
    for name in files:
        (shots / name).write_bytes(name.encode())
    calls, summary = tmp_path / "calls", tmp_path / "summary"
    calls.touch()
    summary.touch()
    run = subprocess.run(
        ["bash", "-e", "-c", _step("publish-pictures", "Commit the pictures to ci-screenshots")["run"]],
        cwd=tmp_path, capture_output=True, text=True,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "CALLS": str(calls), "FAIL": fail, "FLAKY": flaky,
             "GITHUB_STEP_SUMMARY": str(summary), "REPO": "o/r", "RUN_ID": "7", "IMAGE": "brussels-retro"},
    )
    return run.returncode, [json.loads(x) for x in calls.read_text().splitlines()], summary.read_text()


def test_publish_commits_only_the_listed_files(tmp_path):
    code, calls, summary = _publish(tmp_path, ["file-manager.png", "facts.txt", "serial.log", "desktop.png"])
    assert code == 0
    prefix = "/repos/o/r/contents/capture/7/brussels-retro"
    assert [c[0] for c in calls] == [f"{prefix}/file-manager.png", f"{prefix}/facts.txt"]
    body = calls[0][1]
    assert base64.b64decode(body["content"]) == b"file-manager.png"
    assert body["branch"] == "ci-screenshots" and "sha" not in body
    url = "https://raw.githubusercontent.com/o/r/ci-screenshots/capture/7/brussels-retro"
    assert f"![file-manager.png]({url}/file-manager.png)" in summary


def _names(calls):
    return [path.rsplit("/", 1)[1] for path, _ in calls]


def test_publish_without_the_file_manager_picture_keeps_the_rest_and_fails(tmp_path):
    code, calls, summary = _publish(tmp_path, ["terminal.png", "facts.txt"])
    assert code != 0
    assert _names(calls) == ["terminal.png", "facts.txt"]
    assert "file-manager.png" not in summary


@pytest.mark.parametrize("fail", ["file-manager.png", "terminal.png"])
def test_publish_with_a_failed_upload_keeps_the_rest_and_fails(tmp_path, fail):
    files = ["file-manager.png", "terminal.png", "versions.txt"]
    code, calls, summary = _publish(tmp_path, files, fail=fail)
    assert code != 0
    assert _names(calls) == [name for name in files if name != fail]
    assert f"[{fail}]" not in summary and "[versions.txt]" in summary


def test_publish_retries_when_another_writer_moves_the_branch(tmp_path):
    # Runs for the other image and the E2E workflows commit to ci-screenshots
    # too. The Contents API answers 409 when the branch moves during a PUT.
    files = ["file-manager.png", "terminal.png", "hero.png", "facts.txt", "versions.txt"]
    code, calls, summary = _publish(tmp_path, files, flaky="conflict")
    assert code == 0
    assert _names(calls) == files
    assert all(f"[{name}]" in summary for name in files)


def test_publish_reads_the_sha_again_before_each_retry(tmp_path):
    # An update without the sha of the file on the branch is refused.
    code, calls, _ = _publish(tmp_path, ["file-manager.png"], flaky="lost")
    assert code == 0
    assert [body.get("sha") for _, body in calls] == [None, "sha-on-branch", "sha-on-branch"]


def test_job_log_ends_with_facts_and_versions():
    run = _step("capture", "Require file manager and terminal screenshots")["run"]
    assert run.index("shots/facts.txt") < run.index("shots/versions.txt") < run.index("missing=0")


def test_recipe_forwards_install_options():
    for opt in ("--composefs-backend", "--bootloader systemd", "--filesystem",
                "--karg systemd.firstboot=no", "--karg splash", "--karg quiet",
                "--karg console=tty0", "--karg console=ttyS0",
                "--karg systemd.debug_shell=ttyS1"):
        assert opt in RECIPE, opt


def test_installed_disk_gets_debug_shell_karg():
    # capture-screenshots.py needs systemd.debug_shell=ttyS1 on the disk the
    # workflow passes it; the plain install must be told to add it.
    assert "PLAIN_EXTRA_KARGS: systemd.debug_shell=ttyS1" in WF
    script = (REPO / "scripts/plain-install-qemu.sh").read_text()
    assert 'EXTRA_KARGS="${PLAIN_EXTRA_KARGS:-}"' in script
    assert "${EXTRA_KARGS:+ $EXTRA_KARGS}" in script
    assert WF.index("PLAIN_EXTRA_KARGS") < WF.index("plain-test-qemu xfce-linux stable")
