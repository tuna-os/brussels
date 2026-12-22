"""The manual cache diagnosis (#460): two report scripts and their workflow.

The log lines have the format that BuildStream 2.8.1 wrote with the
message-format of buildstream-ci.conf.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "cache-diagnosis.yml"
BOOT = "freedesktop-sdk.bst:bootstrap/"


def _line(action, element, message, elapsed="--:--:--"):
    return f"[08:16:07][{elapsed}][051a569e][{action:>8}:{element:<30}] {message}\n"


def _start_pull(element):
    return _line("pull", element, "START   demo/a/051a569e-pull.20261222-081607.log") + _line(
        "pull", element, "STATUS  Pulling artifact 051a569e <- https://cache.example:11001"
    )


def pull_lost(element):
    """The index lists the artifact, a blob is gone."""
    return (
        _start_pull(element)
        + _line("pull", element, "STATUS  Pulling data for artifact 051a569e <- https://cache.example:11001")
        + _line("pull", element, "INFO    Remote (https://cache.example:11001) does not have artifact 051a569e cached")
        + _line("pull", element, "SKIPPED Pull", "00:00:00")
    )


def pull_ok(element):
    return (
        _start_pull(element)
        + _line("pull", element, "INFO    Pulled artifact 051a569e <- https://cache.example:11001")
        + _line("pull", element, "SUCCESS demo/a/051a569e-pull.20261222-081607.log", "00:00:00")
    )


def build(element):
    return (
        _line("build", element, "START   demo/a/051a569e-build.20261222-081607.log")
        + _line("build", element, "START   Staging sources")
        + _line("build", element, "SUCCESS Staging sources", "00:00:00")
        + _line("build", element, "SUCCESS demo/a/051a569e-build.20261222-081607.log", "00:00:09")
    )


def _run(script, *args):
    out = subprocess.run(
        [sys.executable, "-I", str(REPO / "scripts" / script), *map(str, args)],
        check=True, capture_output=True, text=True, timeout=30,
    ).stdout
    return dict(line.split("=", 1) for line in out.splitlines())


def compare(tmp_path, plan=None, logs=None, notes="", run_id="123"):
    (tmp_path / "plan").mkdir()
    (tmp_path / "final").mkdir()
    if plan is not None:
        target = tmp_path / "plan" / "plan-report-xfce-linux"
        target.mkdir()
        (target / "plan-artifacts.txt").write_text(plan)
    for name, text in (logs or {}).items():
        target = tmp_path / "final" / "final-logs-xfce-linux"
        target.mkdir(exist_ok=True)
        (target / name).write_text(text)
    (tmp_path / "notes.txt").write_text(notes)
    outputs = _run(
        "compare_plan_pulls.py", "--run-id", run_id, "--plan", tmp_path / "plan", "--final-logs", tmp_path / "final",
        "--build-logs", tmp_path / "absent", "--notes", tmp_path / "notes.txt", "--out", tmp_path / "out",
    )
    return outputs, (tmp_path / "out" / "report.md").read_text()


PLAN = f"   available {BOOT}gcc.bst\n   available {BOOT}glibc.bst\n  not cached oci/xfce-linux.bst\n"


def test_listed_elements_built_after_a_lost_pull_give_pulls_failed(tmp_path):
    log = pull_lost(f"{BOOT}gcc.bst") + build(f"{BOOT}gcc.bst") + pull_ok(f"{BOOT}glibc.bst")
    log += pull_lost("oci/xfce-linux.bst") + build("oci/xfce-linux.bst")
    outputs, report = compare(tmp_path, PLAN, {"build-final.log": log})
    assert outputs["artifact_name"] == "compare-run-pulls-failed"
    assert "built 2 elements" in outputs["notice"]
    assert "1 were listed as available" in outputs["notice"]
    assert "does not have artifact 051a569e cached" in report
    # glibc was pulled and not built.
    assert "glibc" not in report
    rows = (tmp_path / "out" / "elements.tsv").read_text().splitlines()
    assert any(r.startswith(f"{BOOT}gcc.bst\tavailable\tfailed or not available\tbuild-final.log\t") for r in rows)
    assert any(r.startswith("oci/xfce-linux.bst\tnot cached\tfailed or not available\t") for r in rows)


def test_a_retry_that_succeeds_is_a_successful_pull(tmp_path):
    name = f"{BOOT}gcc.bst"
    log = _line("pull", name, "FAILURE Try #1 failed, retrying", "00:00:01") + pull_ok(name) + build(name)
    outputs, _ = compare(tmp_path, PLAN, {"build-final.log": log})
    assert outputs["artifact_name"] == "compare-run-pulls-not-the-cause"


def test_elements_the_plan_did_not_list_give_pulls_not_the_cause(tmp_path):
    log = pull_lost("oci/xfce-linux.bst") + build("oci/xfce-linux.bst")
    outputs, _ = compare(tmp_path, PLAN, {"build-final.log": log})
    assert outputs["artifact_name"] == "compare-run-pulls-not-the-cause"


def test_variant_only_log_is_read(tmp_path):
    log = pull_lost(f"{BOOT}gcc.bst") + build(f"{BOOT}gcc.bst")
    outputs, report = compare(tmp_path, PLAN, {"build-retro.log": log})
    assert outputs["artifact_name"] == "compare-run-pulls-failed"
    assert "build-retro.log" in report


@pytest.mark.parametrize(
    "plan, logs, reason",
    [
        (None, {"build-final.log": pull_lost(f"{BOOT}gcc.bst") + build(f"{BOOT}gcc.bst")}, "no plan-artifacts.txt"),
        ("bst: error\n", {"build-final.log": build(f"{BOOT}gcc.bst")}, "no element lines"),
        (PLAN, None, "no final log"),
        (PLAN, {"build-final.log": "nothing here\n"}, "no element build"),
        (PLAN, {"build-final.log": build(f"{BOOT}gcc.bst")}, "no pull result line"),
        # Another element has a pull line; the listed one that was built has none.
        (PLAN, {"build-final.log": pull_ok("x.bst") + build(f"{BOOT}gcc.bst")}, "have no pull result line"),
        (PLAN, {"build-final.log": pull_lost("x.bst") + build("x.bst")}, "in the plan"),
    ],
)
def test_missing_data_is_inconclusive(tmp_path, plan, logs, reason):
    outputs, report = compare(tmp_path, plan, logs, notes="final-logs-xfce-linux expired=true\n")
    assert outputs["artifact_name"] == "compare-run-inconclusive"
    assert reason in report
    assert "final-logs-xfce-linux expired=true" in report


def test_unrecognised_pull_lines_are_sampled_and_cannot_be_runner_commands(tmp_path):
    log = "::error::pull went wrong\n##[error]pull `x`\n" + build(f"{BOOT}gcc.bst")
    _, report = compare(tmp_path, PLAN, {"build-final.log": log})
    assert "pull went wrong" in report
    assert "::" not in report
    assert "##[" not in report


def query(tmp_path, stdout, stderr, code="0", seconds="630"):
    (tmp_path / "stdout.txt").write_text(stdout)
    (tmp_path / "stderr.txt").write_text(stderr)
    outputs = _run(
        "cache_query_report.py", "--stdout", tmp_path / "stdout.txt", "--stderr", tmp_path / "stderr.txt",
        "--exit-code", code, "--seconds", seconds, "--limit-minutes", "90", "--out", tmp_path / "out",
    )
    return outputs, (tmp_path / "out" / "report.md").read_text()


LISTED = "{} is listed but cannot be pulled: https://cache.example:11001: 2 blobs missing, first {}"


def test_query_report_counts_elements_and_time(tmp_path):
    names = [f"{BOOT}{n}.bst" for n in ("gcc", "glibc", "zlib")]
    stdout = f"   available {names[0]}\n  not cached {names[1]}\n  not cached {names[2]}\n"
    # Two threads can print on one line.
    stderr = LISTED.format(names[1], "ab" * 32) + LISTED.format(names[2], "cd" * 32) + "\n\n"
    outputs, report = query(tmp_path, stdout, stderr)
    assert outputs["artifact_name"] == "query-caches-2unpullable-630s"
    assert outputs["ok"] == "true"
    assert "3 elements, 1 available, 2 listed but cannot be pulled" in outputs["notice"]
    assert "11.7%" in outputs["notice"]
    assert f"- {names[1]}\n" in report and f"- {names[2]}\n" in report


@pytest.mark.parametrize(
    "stdout, stderr, code, seconds, name, ok",
    [
        ("", "boom\n", "1", "12", "query-caches-failed-12s", "false"),
        ("", "", "0", "12", "query-caches-failed-12s", "false"),
        ("", "", "", "", "query-caches-not-run", "false"),
        # The index alone was asked, so "0 unpullable" would be wrong.
        (
            "   available a.bst\n",
            "bst_parallel_query: cannot check artifact content (x); asking the remotes' index only\n",
            "0", "12", "query-caches-unchecked-12s", "false",
        ),
    ],
)
def test_a_query_without_an_answer_does_not_report_zero(tmp_path, stdout, stderr, code, seconds, name, ok):
    outputs, _ = query(tmp_path, stdout, stderr, code, seconds)
    assert outputs["artifact_name"] == name
    assert outputs["ok"] == ok


def _workflow():
    data = yaml.safe_load(WORKFLOW.read_text())
    return data.get("on", data.get(True)), data


def test_workflow_is_dispatch_only_and_read_only():
    on, workflow = _workflow()
    assert set(on) == {"workflow_dispatch"}
    assert on["workflow_dispatch"]["inputs"]["run_id"]["default"] == "50918509114"
    assert workflow["permissions"] == {"contents": "read", "actions": "read"}
    assert set(workflow["jobs"]) == {"compare-run", "query-caches"}
    for job in workflow["jobs"].values():
        assert "permissions" not in job and "needs" not in job
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step["name"]
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False
    assert "secrets." not in WORKFLOW.read_text()


def test_workflow_uses_the_image_of_the_build():
    image = yaml.safe_load((WORKFLOWS / "build-multirunner.yml").read_text())["env"]["BST2_IMAGE"]
    assert _workflow()[1]["env"]["BST2_IMAGE"] == image


def test_workflow_reads_the_bst_ci_pin(tmp_path):
    steps = {s.get("name"): s for s in _workflow()[1]["jobs"]["query-caches"]["steps"]}
    output = tmp_path / "output"
    subprocess.run(
        ["bash", "-e", "-c", steps["Read the bst-ci pin"]["run"]],
        cwd=REPO, check=True, env={"PATH": "/usr/bin:/bin", "GITHUB_OUTPUT": str(output)},
    )
    pin = re.search(r"^BST_CI_COMMIT=(\S+)$", (REPO / "scripts/cas-restore-stream.sh").read_text(), re.M).group(1)
    assert output.read_text() == f"commit={pin}\n"
    assert pin not in WORKFLOW.read_text()


@pytest.mark.parametrize("run_id, good", [("50918509114", True), ("1; id", False), ("", False), ("1\n2", False)])
def test_run_id_must_be_digits(tmp_path, run_id, good):
    steps = {s.get("name"): s for s in _workflow()[1]["jobs"]["compare-run"]["steps"]}
    output = tmp_path / "output"
    output.write_text("")
    result = subprocess.run(
        ["bash", "-e", "-c", steps["Check the run ID"]["run"]],
        env={"PATH": "/usr/bin:/bin", "GITHUB_OUTPUT": str(output), "INPUT_RUN_ID": run_id},
    )
    assert (result.returncode == 0) is good
    assert output.read_text() == (f"run_id={run_id}\n" if good else "")


def test_failed_download_leaves_no_partial_files(tmp_path):
    """`gh run download` that stops half-way must read as missing data."""
    steps = {s.get("name"): s for s in _workflow()[1]["jobs"]["compare-run"]["steps"]}
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(
        "#!/bin/bash\n"
        'if [ "$1" = api ]; then echo "final-logs-xfce-linux expired=true"; exit 0; fi\n'
        'for a; do last="$a"; done\n'
        'mkdir -p "$last/x"; echo data > "$last/x/file"\n'
        'case "$*" in *final-logs*) echo "no valid artifacts found to download" >&2; exit 1 ;; esac\n'
    )
    gh.chmod(0o755)
    subprocess.run(
        ["bash", "-e", "-c", steps["Download the run's artifacts"]["run"]], check=True,
        env={"PATH": f"{gh.parent}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "RUN_ID": "1", "GH_REPO": "o/r"},
    )
    base = tmp_path / "run-artifacts"
    assert (base / "plan-report/x/file").is_file()
    assert list((base / "final-logs").iterdir()) == []
    notes = (tmp_path / "notes.txt").read_text()
    assert "expired=true" in notes
    assert "no valid artifacts found" in notes
