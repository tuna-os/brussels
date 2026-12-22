"""Release writes run from an allowed branch only (#453).

A manual dispatch can start a workflow on any branch, with that branch's copy
of the build. So each step or job that writes a release tag or the `stable`
branch needs a branch condition as a top-level `&&` term: inside an `||` the term
does not limit anything. Builds and dry runs stay available on every branch.

build-iso.yml is not covered here; #296 tracks it.
"""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
GUARD = "github.event.repository.default_branch == github.ref_name"
# build-multirunner.yml also makes the `:stable` tags: promote-stable.yml
# dispatches it on the branch `stable`. A default-branch guard there would
# stop every promotion, so it keeps this two-branch list.
CHANNELS = "(github.ref == 'refs/heads/main' || github.ref == 'refs/heads/stable')"
WRITE = re.compile(r"podman push|skopeo copy|publish-alias\.sh|git push")

# workflow -> every step that must have the guard
GUARDED = {
    "rollback-stable.yml": {"Roll back image tags", "Move stable branch"},
    "build-and-publish-xfce-linux.yml": {
        "Refuse to publish the test-signed loader",
        "Login to GHCR",
        "Push to GHCR",
        "Verify published image",
    },
}
# A scheduled run always uses the default branch, but its payload may have no
# `repository`. The plain guard could then skip the weekly promotion.
SCHEDULE_OR_GUARD = f"(github.event_name == 'schedule' || {GUARD})"
# Workflows with nothing but the write: the whole job has the guard, so a
# skipped write cannot be followed by a dispatch or by a success summary.
JOB_GUARDED = {
    "promote-stable.yml": SCHEDULE_OR_GUARD,
    "build-bst2-mirror.yml": GUARD,
}
# These write too, but not under the default-branch rule.
OTHER_WRITERS = {
    "build-multirunner.yml",  # CHANNELS, tested below
    "track-bst-sources.yml",  # pushes auto/* branches for pull requests
}


def and_terms(condition):
    """The top-level `&&` terms of a condition; [] if it has a top-level `||`."""
    text = str(condition or "").strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2]
    terms, depth, start = [], 0, 0
    for i, char in enumerate(text):
        depth += (char == "(") - (char == ")")
        if depth == 0 and text.startswith("||", i):
            return []
        if depth == 0 and text.startswith("&&", i):
            terms.append(text[start:i].strip())
            start = i + 2
    return [*terms, text[start:].strip()]


def steps_of(workflow, job=None):
    jobs = yaml.safe_load((WORKFLOWS / workflow).read_text())["jobs"]
    return [step for name, body in jobs.items() if job in (None, name) for step in body.get("steps", [])]


def writers(steps):
    return {step.get("name", "<unnamed step>") for step in steps if WRITE.search(step.get("run", ""))}


def test_and_terms_accepts_only_a_top_level_term():
    assert GUARD in and_terms(f"${{{{ {GUARD} && (a || b) }}}}")
    for weak in (None, "a", f"{GUARD} || a", f"a && ({GUARD} || b)", f"a && !({GUARD})"):
        assert GUARD not in and_terms(weak), weak


@pytest.mark.parametrize("workflow", GUARDED)
def test_release_writes_need_the_default_branch(workflow):
    steps = steps_of(workflow)
    found = writers(steps)
    assert found, "no write step found: the pattern no longer matches the workflow"
    required = GUARDED[workflow] | found
    assert required <= {step.get("name") for step in steps}
    missing = [s["name"] for s in steps if s.get("name") in required and GUARD not in and_terms(s.get("if"))]
    assert not missing, f"{workflow}: no default-branch guard on {missing}"


@pytest.mark.parametrize("workflow", GUARDED)
def test_builds_and_dry_runs_stay_available_on_any_branch(workflow):
    jobs = yaml.safe_load((WORKFLOWS / workflow).read_text())["jobs"]
    assert not any("if" in job for job in jobs.values())
    limited = {s["name"] for s in steps_of(workflow) if "default_branch" in str(s.get("if"))}
    assert limited == GUARDED[workflow]


@pytest.mark.parametrize("workflow", JOB_GUARDED)
def test_write_only_workflows_guard_every_job(workflow):
    jobs = yaml.safe_load((WORKFLOWS / workflow).read_text())["jobs"]
    assert writers(steps_of(workflow)), "no write step found: the pattern no longer matches the workflow"
    missing = [name for name, job in jobs.items() if JOB_GUARDED[workflow] not in and_terms(job.get("if"))]
    assert not missing, f"{workflow}: no default-branch guard on job {missing}"


def test_the_installer_image_is_published_from_the_default_branch_only():
    job = yaml.safe_load((WORKFLOWS / "image-installer.yml").read_text())["jobs"]["e2e"]
    assert "if" not in job, "the end-to-end test stays available on any branch"
    terms = and_terms(job["with"]["publish"])
    assert GUARD in terms and "inputs.publish" in terms


def test_every_workflow_that_writes_is_listed_here():
    found = {path.name for path in WORKFLOWS.glob("*.y*ml") if writers(steps_of(path.name))}
    assert found == GUARDED.keys() | JOB_GUARDED.keys() | OTHER_WRITERS


def test_a_rollback_that_moved_nothing_says_so():
    summary = next(s for s in steps_of("rollback-stable.yml") if s.get("name") == "Summary")
    assert "github.event.repository.default_branch != github.ref_name" in summary["run"]
    assert "NOTHING MOVED" in summary["run"]


def test_the_multirunner_publishes_only_from_the_channel_branches():
    steps = steps_of("build-multirunner.yml", "publish")
    found = writers(steps)
    assert {"Push to GHCR", "Publish alias names at the same digest", "Push variant images to GHCR"} <= found
    for step in steps:
        if step.get("name") in found:
            assert CHANNELS in and_terms(step.get("if")), step["name"]
