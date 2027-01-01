from pathlib import Path
import re

REPO = Path(__file__).resolve().parents[2]


def test_multirunner_just_setup_is_pinned():
    workflow = (REPO / ".github/workflows/build-multirunner.yml").read_text()
    steps = [
        block
        for block in workflow.split("\n      - ")
        if block.startswith("name: Setup Just\n")
    ]

    assert len(steps) == 3
    versions = []
    for step in steps:
        assert "uses: extractions/setup-just@v4.0.0" in step
        pin = re.search(r"(?m)^\s+just-version:\s*(['\"]?)(\d+\.\d+\.\d+)\1\s*$", step)
        assert pin, f"just-version must be an exact X.Y.Z:\n{step}"
        versions.append(pin.group(2))
        assert "zizmor: ignore[unpinned-tools]" not in step
    assert len(set(versions)) == 1, f"just-version pins differ: {versions}"


def test_just_lint_runs_without_privileged_mode():
    justfile = (REPO / "Justfile").read_text()
    lint = justfile.split("\nlint:\n", 1)[1].split("\n# ── Dashboard", 1)[0]

    assert "--privileged" not in lint
    assert "--pull=never" in lint
    assert "Keep --pull=never to lint the local exported image" in lint
