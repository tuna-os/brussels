"""An aarch64 dispatch is a build check: it publishes nothing."""

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
BUILD = yaml.safe_load((REPO / ".github/workflows/build-multirunner.yml").read_text())
FINAL = {s.get("name"): s for s in BUILD["jobs"]["build_final"]["steps"]}


def test_an_aarch64_run_stages_nothing():
    """Every job after build_final needs the staged digest."""
    for name in ("Keep the variant layer trees", "Upload the variant layer trees", "Stage the unsigned image"):
        assert "&& inputs.arch != 'aarch64' &&" in FINAL[name]["if"], name
    assert "inputs.arch != 'aarch64'" in FINAL["Build + lint variant images (no publish)"]["if"]


def test_the_plan_and_the_final_job_use_the_same_architecture():
    assert BUILD["jobs"]["multirunner"]["with"]["arch"] == "${{ inputs.arch || 'x86_64' }}"
    assert "'ubuntu-26.04-arm'" in BUILD["jobs"]["build_final"]["runs-on"]
