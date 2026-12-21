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

    assert len(steps) == 2
    for step in steps:
        assert "uses: extractions/setup-just@v4.0.0" in step
        assert re.search(r"(?m)^\s+just-version:\s*['\"]?1\.59\.0['\"]?\s*$", step)
        assert "zizmor: ignore[unpinned-tools]" not in step


def test_just_lint_runs_without_privileged_mode():
    justfile = (REPO / "Justfile").read_text()
    lint = justfile.split("\nlint:\n", 1)[1].split("\n# ── Dashboard", 1)[0]

    assert "--privileged" not in lint
    assert "--pull=never" in lint
    assert "Keep --pull=never to lint the local exported image" in lint
