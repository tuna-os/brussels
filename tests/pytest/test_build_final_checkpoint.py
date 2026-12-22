"""build_final keeps its progress when the build times out (#330).

A timed-out build_final saved nothing, so every night started cold and hit the
same limit. The element cache watcher now saves each element that build_final
builds, also when the build fails (#459). The build timeout leaves room for the
last push inside the job limit, and the log is kept. Core and the chunks save
their progress in archives, and build_final restores them when a planned
element is missing from the element cache (#315).
"""

import os
import re
import subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
JOBS = yaml.safe_load((REPO / ".github/workflows/build-multirunner.yml").read_text())["jobs"]
JOB = JOBS["build_final"]
ESTIMATE_FILE = REPO / ".github/workflows/estimate-build.yml"
STEPS = {s["name"]: s for s in JOB["steps"] if "name" in s}


START = "Start the element cache push"
FINISH = "Finish the element cache push"
# Records its arguments; `pull` writes $MISSING to the --missing file and
# `watch` runs until the --stop-file exists, as bst-ci's element_cache.py does.
STUB = """\
import os, sys, time
from pathlib import Path

args = sys.argv[1:]
with open(os.environ["CALLS"], "a") as calls:
    calls.write(" ".join(args) + "\\n")
if args[0] == "ref":
    print("ghcr.io/o/r/bst-cache-xfce-linux")
if args[0] == "pull":
    Path(args[args.index("--missing") + 1]).write_text(os.environ["MISSING"])
if args[0] == "watch":
    while not os.path.exists(args[args.index("--stop-file") + 1]):
        time.sleep(0.05)
    print("element cache: 3 artifacts pushed, 0 not pushed", flush=True)
"""


def _run_step(name, tmp_path, **env):
    """Run a step's script in a fake runner; return its step outputs."""
    commit = "a" * 40
    (tmp_path / "scripts").mkdir(exist_ok=True)
    (tmp_path / "scripts/cas-restore-stream.sh").write_text(f"BST_CI_COMMIT={commit}\n")
    bst_ci = tmp_path / f".cache/bst-ci/restore-{commit}/scripts"
    bst_ci.mkdir(parents=True, exist_ok=True)
    (bst_ci / "element_cache.py").write_text(STUB)
    output = tmp_path / "output"
    output.write_text("")
    subprocess.run(
        ["bash", "-e", "-c", STEPS[name]["run"]],
        cwd=tmp_path, check=True, timeout=60,
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            "RUNNER_TEMP": str(tmp_path),
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            "GITHUB_REPOSITORY": "o/r",
            "IMAGE_NAME": "xfce-linux",
            "CALLS": str(tmp_path / "calls"),
            **env,
        },
    )
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


def test_keys_come_from_the_plan_artifact():
    """The keys of the full plan do not fit in an environment variable (#459)."""
    download = STEPS["Download the build plan"]
    assert download["uses"].startswith("actions/download-artifact@")
    assert download["if"] == "needs.multirunner.outputs.plan_artifact != ''"
    assert download["continue-on-error"] is True
    assert download["with"]["name"] == "${{ needs.multirunner.outputs.plan_artifact }}"
    assert download["with"]["path"] == "${{ runner.temp }}/plan"
    assert "ELEMENT_KEYS" not in str(JOB)


def test_pull_gets_the_unplanned_elements_too(tmp_path):
    outputs = _run_step("Pull the element cache", tmp_path, MISSING="")
    assert outputs["complete"] == "true"
    pull = (tmp_path / "calls").read_text().splitlines()[-1]
    assert f"--plan-keys {tmp_path}/plan/plan-keys.txt" in pull
    assert f"--graph-keys {tmp_path}/plan/graph-keys.txt" in pull


def test_stage_archives_are_restored_when_a_key_is_missing(tmp_path):
    """Without a plan file, `pull` reports one missing key, so this covers that too (#315)."""
    outputs = _run_step("Pull the element cache", tmp_path, MISSING="0" * 64 + "\n")
    assert "complete" not in outputs
    # A pull that stops with an error also leaves `complete` empty.
    assert STEPS["Pull the element cache"]["continue-on-error"] is True
    assert STEPS["Download and Merge CAS Chunks"]["if"] == "steps.element_cache.outputs.complete != 'true'"


def test_watch_saves_what_the_final_job_builds(tmp_path):
    """The watcher starts in one step and makes its last push in another (#459)."""
    script = tmp_path / f".cache/bst-ci/restore-{'a' * 40}/scripts/element_cache.py"
    started = _run_step(START, tmp_path, SCRIPT=str(script), BASE="ghcr.io/o/r/c", OWN_KEYS="")
    _run_step(FINISH, tmp_path, WATCH_PID=started["pid"])
    watch = (tmp_path / "calls").read_text().splitlines()[-1]
    assert watch.startswith(f"watch {tmp_path}/.cache/buildstream ghcr.io/o/r/c ")
    assert f"--plan-keys {tmp_path}/plan/plan-keys.txt" in watch
    assert f"--graph-keys {tmp_path}/plan/graph-keys.txt" in watch
    assert (tmp_path / "summary").read_text() == "element cache: 3 artifacts pushed, 0 not pushed\n"


def test_watch_surrounds_the_builds_and_stops_after_a_failure():
    names = [s.get("name") for s in JOB["steps"]]
    assert (
        names.index("Download and Merge CAS Chunks")
        < names.index(START)
        < names.index("Build Final Target")
        < names.index("Build variant layers")
        < names.index(FINISH)
        < names.index("Check out the artifact and free the CAS")
    )
    assert "github.event_name != 'pull_request'" in STEPS[START]["if"]
    assert "steps.plan.outcome == 'success'" in STEPS[START]["if"]
    assert STEPS[FINISH]["if"] == "always() && steps.element_cache_push.outputs.pid != ''"
    for name in (START, FINISH):
        assert STEPS[name]["continue-on-error"] is True
    # A build that ignores SIGTERM must not use the time of the last push.
    for name in ("Build Final Target", "Build variant layers"):
        assert "timeout --kill-after=5m " in STEPS[name]["run"]
        assert "continue-on-error" not in STEPS[name]
    assert JOB["permissions"] == {"contents": "read", "packages": "write"}


def test_restore_prefers_the_archives_of_this_ref(tmp_path):
    """bst-ci writes the archives of a branch run under `cache_tag`, not latest."""
    step = STEPS["Download and Merge CAS Chunks"]
    assert step["env"]["CACHE_TAG"] == "${{ needs.multirunner.outputs.cache_tag || 'latest' }}"
    script = step["run"].replace("${{ github.repository }}", "o/r")
    (tmp_path / "scripts").mkdir()
    restore = tmp_path / "scripts/cas-restore-stream.sh"
    restore.write_text('#!/bin/sh\necho "${1##*/cache-xfce-linux-}" >> "$HOME/refs"\nexit 1\n')
    restore.chmod(0o755)

    def refs(cache_tag, core_tag):
        (tmp_path / "refs").unlink(missing_ok=True)
        subprocess.run(
            ["bash", "-e", "-c", script], cwd=tmp_path, check=True, capture_output=True,
            env={
                "PATH": os.environ["PATH"], "HOME": str(tmp_path), "IMAGE_NAME": "xfce-linux",
                "MATRIX_KEYS": '["c0"]', "CACHE_KEYS": '{"c0": "k"}',
                "CORE_TAG": core_tag, "CACHE_TAG": cache_tag,
            },
        )
        return (tmp_path / "refs").read_text().split()

    assert refs("latest", "latest") == ["core:latest", "c0:k", "c0:latest"]
    assert refs("latest", "corekey") == ["core:corekey", "core:latest", "c0:k", "c0:latest"]
    assert refs("ref-1", "latest") == [
        "core:ref-1", "core:latest", "c0:ref-1-k", "c0:ref-1", "c0:k", "c0:latest",
    ]
    assert refs("ref-1", "ref-1-corekey")[0] == "core:ref-1-corekey"


def test_build_timeout_leaves_room_for_the_last_push():
    minutes = int(re.search(r"timeout --kill-after=5m (\d+)m just bst .*build-final", STEPS["Build Final Target"]["run"]).group(1))
    variant_minutes = int(re.search(r"timeout --kill-after=5m (\d+)m just bst", STEPS["Build variant layers"]["run"]).group(1))
    assert JOB["timeout-minutes"] - minutes - variant_minutes >= 90


def test_remote_plan_and_element_cache_change_together():
    """The two inputs go off and on as a pair (#315); see the comment above them."""
    inputs = JOBS["multirunner"]["with"]
    assert isinstance(inputs["plan_from_remotes"], bool)
    assert inputs["plan_from_remotes"] is inputs["element_cache"]


def test_every_element_is_planned_and_no_stage_is_left_out():
    """The nightly started cold each night with these two inputs on (#315).

    To turn them on again, first meet the condition in the comment above the
    inputs in build-multirunner.yml, then change this test in the same PR.
    """
    inputs = JOBS["multirunner"]["with"]
    assert inputs["plan_from_remotes"] is False
    assert inputs["element_cache"] is False
    # Core and the chunks save partial work, so that later runs continue from it.
    assert inputs["soft_core_budget"] is True
    assert inputs["soft_chunk_budget"] is True


def test_estimate_describes_the_nightly_plan():
    """estimate-build.yml copies the nightly's plan inputs; they must not drift apart (#315).

    plan_from_remotes is the one accepted difference. It holds only while the
    nightly plans every element, and the comment above the input explains it.
    """
    nightly = JOBS["multirunner"]["with"]
    estimate = yaml.safe_load(ESTIMATE_FILE.read_text())["jobs"]["estimate"]["with"]
    for name in ("image_name", "bst_target", "core_split", "extra_core_targets"):
        assert estimate[name] == nightly[name], name
    # The nightly's value is an expression with the default for scheduled runs.
    assert nightly["num_chunks"] == "${{ inputs.num_chunks || '%s' }}" % estimate["num_chunks"]

    assert estimate["plan_from_remotes"] is True
    comment = re.search(r"((?: +#.*\n)*) +plan_from_remotes:", ESTIMATE_FILE.read_text()).group(1)
    differs = nightly["plan_from_remotes"] is not True
    # Equal again: delete the comment. Different: the comment has to say why.
    assert ("build-multirunner.yml" in comment and "#315" in comment) is differs


def test_build_log_is_summarised_and_uploaded():
    summary = STEPS["Summarise the final build"]
    assert summary["if"] == "always()"
    assert "build-final.log" in summary["run"]
    uploads = [x for x in JOB["steps"] if x.get("name") == "Upload build logs"]
    assert len(uploads) == 1
    upload = uploads[0]
    assert upload["if"] == "always()"
    assert upload["with"]["path"] == "logs/"
    assert upload["with"]["retention-days"] == 7


def test_summary_reads_buildstream_ci_log_format(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/build-final.log").write_text(
        "[10:00:00][00:00:00][abcd1234][ build:a.bst ] START   a.bst\n"
        "[10:00:05][00:00:05][abcd1234][ build:a.bst ] SUCCESS Staging dependencies\n"
        "[10:09:00][00:09:00][abcd1234][ build:a.bst ] SUCCESS a/a.bst/build.log\n"
        "[10:01:00][00:01:00][ef567890][ build:b.bst ] SUCCESS b/b.bst/build.log\n"
        "[10:02:00][00:00:02][ef567890][  pull:c.bst ] SUCCESS c/c.bst/pull.log\n"
        "[10:03:00][00:00:09][ef567890][ build:d.bst ] FAILURE Command failed\n"
        "[10:03:00][00:00:08][ef567890][ build:d.bst ] FAILURE Running commands\n"
    )
    out = subprocess.run(
        ["bash", "-c", STEPS["Summarise the final build"]["run"]],
        cwd=tmp_path, capture_output=True, text=True, check=True,
    ).stdout
    assert "built: 2\n" in out
    assert "pulled from a cache: 1\n" in out
    assert "failed: 1\n" in out
    assert out.index("00:09:00 a.bst") < out.index("00:01:00 b.bst")


def test_retro_docs_record_the_passing_build():
    docs = (REPO / "docs/retro.md").read_text()
    assert "There is no public image yet" not in docs
    assert "actions/runs/51022327225" in docs
