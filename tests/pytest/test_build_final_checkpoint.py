"""build_final keeps its progress when the build times out (#330).

A timed-out build_final saved nothing, so every night started cold and hit the
same limit. When the element cache is on, it is filled even after a failed build.
The build timeout leaves room for the fill inside the job limit, and the log is
kept. While the element cache is off, core and the chunks save the progress
and build_final restores their archives (#315).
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


def test_fill_runs_after_a_failed_build():
    cond = STEPS["Fill the element cache"]["if"]
    assert "always()" in cond
    assert "github.event_name != 'pull_request'" in cond
    assert STEPS["Fill the element cache"]["continue-on-error"] is True


def test_build_timeout_leaves_room_for_the_fill():
    minutes = int(re.search(r"timeout (\d+)m just bst .*build-final", STEPS["Build Final Target"]["run"]).group(1))
    variant_minutes = int(re.search(r"timeout (\d+)m just bst", STEPS["Build variant layers"]["run"]).group(1))
    assert JOB["timeout-minutes"] - minutes - variant_minutes >= 90


def test_remote_plan_and_element_cache_change_together():
    """One without the other breaks build_final (#315).

    A full plan with the element cache can put more keys in one environment
    variable than Linux accepts (128 KiB).
    """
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


def test_stage_archives_are_restored_without_element_keys(tmp_path):
    """element_cache: false gives no keys; build_final must then restore the archives (#315)."""
    pull = STEPS["Pull the element cache"]
    assert pull["env"]["ELEMENT_KEYS"] == "${{ needs.multirunner.outputs.element_keys }}"
    output = tmp_path / "output"
    output.touch()
    subprocess.run(
        ["bash", "-c", pull["run"]],
        cwd=tmp_path, check=True,
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            "RUNNER_TEMP": str(tmp_path),
            "GITHUB_OUTPUT": str(output),
            "ELEMENT_KEYS": "",
        },
    )
    # No output: `complete` is not 'true', and `script` is empty.
    assert output.read_text() == ""
    assert STEPS["Download and Merge CAS Chunks"]["if"] == "steps.element_cache.outputs.complete != 'true'"
    assert "steps.element_cache.outputs.script != ''" in STEPS["Fill the element cache"]["if"]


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


def test_retro_docs_do_not_claim_a_passing_build():
    assert "The CI build of `brussels-retro` has passed" not in (REPO / "docs/retro.md").read_text()
