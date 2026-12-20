"""build_final keeps its progress when the build times out (#330).

A timed-out build_final saved nothing, so every night started cold and hit the
same limit. The element cache is filled even after a failed build, the build
timeout leaves room for the fill inside the job limit, and the log is kept.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
JOB = yaml.safe_load((REPO / ".github/workflows/build-multirunner.yml").read_text())["jobs"]["build_final"]
STEPS = {s["name"]: s for s in JOB["steps"] if "name" in s}


def test_fill_runs_after_a_failed_build():
    cond = STEPS["Fill the element cache"]["if"]
    assert "always()" in cond
    assert "github.event_name != 'pull_request'" in cond
    assert STEPS["Fill the element cache"]["continue-on-error"] is True


def test_build_timeout_leaves_room_for_the_fill():
    minutes = int(re.search(r"timeout (\d+)m just bst .*build-final", STEPS["Build Final Target"]["run"]).group(1))
    assert minutes <= 270
    assert JOB["timeout-minutes"] - minutes >= 30


def test_build_log_is_summarised_and_uploaded():
    summary = STEPS["Summarise the final build"]
    assert summary["if"] == "always()"
    assert "build-final.log" in summary["run"]
    upload = STEPS["Upload build logs"]
    assert upload["if"] == "always()"
    assert upload["with"]["path"] == "logs/"
    assert upload["with"]["retention-days"] == 7


def test_retro_docs_do_not_claim_a_passing_build():
    assert "The CI build of `brussels-retro` has passed" not in (REPO / "docs/retro.md").read_text()
