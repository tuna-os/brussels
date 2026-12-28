"""The manual cache diagnosis (#460): two report scripts and their workflow.

The log lines have the format that BuildStream 2.8.1 wrote with the
message-format of buildstream-ci.conf.
"""

import contextlib
import importlib.util
import io
import re
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "cache-diagnosis.yml"
BOOT = "freedesktop-sdk.bst:bootstrap/"

_spec = importlib.util.spec_from_file_location("scripts.compare_plan_pulls", REPO / "scripts" / "compare_plan_pulls.py")
cpp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cpp)
FAILED, SUCCEEDED, NO_LINE = cpp.FAILED, cpp.SUCCEEDED, cpp.NO_LINE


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


def _main(tmp_path, run_id="123"):
    """Run main() of compare_plan_pulls.py in this process, so that the
    mutation run sees which tests reach it; returns what it prints."""
    argv = [
        "compare_plan_pulls.py", "--run-id", run_id, "--plan", tmp_path / "plan", "--final-logs", tmp_path / "final",
        "--build-logs", tmp_path / "absent", "--notes", tmp_path / "notes.txt", "--out", tmp_path / "out",
    ]
    out = io.StringIO()
    with mock.patch.object(sys, "argv", list(map(str, argv))), contextlib.redirect_stdout(out):
        cpp.main()
    return dict(line.split("=", 1) for line in out.getvalue().splitlines())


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
    outputs = _main(tmp_path, run_id)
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


# The tests below pin the decisions of scripts/compare_plan_pulls.py one by
# one (#500): `mutmut run` (docs/mutation-testing.md) changes an operator at a
# time and every change must fail one of them.

BUILD_LOG = "demo/a/051a569e-build.20261222-081607.log"
PULL_LOG = "demo/a/051a569e-pull.20261222-081607.log"


def _parse(tmp_path, text, name="x.log"):
    path = tmp_path / name
    path.write_text(text)
    return cpp.parse_log(path)


@pytest.mark.parametrize(
    "action, message, built",
    [
        # A failed build had started, with or without a log path.
        ("FAILURE", "Command failed", True),
        ("FAILURE", BUILD_LOG, True),
        # START and SUCCESS count only with the path of the task log: a job that
        # hit its time limit has START, and the steps inside a build have none.
        ("START", BUILD_LOG, True),
        ("SUCCESS", BUILD_LOG, True),
        ("START", "Staging sources", False),
        ("SUCCESS", "Staging sources", False),
        ("START", "Staging " + BUILD_LOG + " x", False),
        # Other actions do not start a build, even with a log path.
        ("STATUS", BUILD_LOG, False),
        ("INFO", BUILD_LOG, False),
        ("SKIPPED", BUILD_LOG, False),
    ],
)
def test_parse_log_counts_a_build_by_its_action_and_log_path(tmp_path, action, message, built):
    got, pulls, _ = _parse(tmp_path, _line("build", "a.bst", f"{action:<7} {message}"))
    assert got == ({"a.bst"} if built else set())
    assert pulls == {}


@pytest.mark.parametrize(
    "lines, expected",
    [
        # How a pull ends.
        ([("SUCCESS", PULL_LOG)], (SUCCEEDED, "SUCCESS " + PULL_LOG)),
        ([("SKIPPED", "Pull")], (FAILED, "SKIPPED Pull")),
        ([("FAILURE", "boom")], (FAILED, "FAILURE boom")),
        ([("BUG", "boom")], (FAILED, "BUG     boom")),
        # SUCCESS without the log path is not a pull, and neither are the lines before the end.
        ([("SUCCESS", "Pull")], None),
        ([("SUCCESS", "Pulled artifact 051a569e")], None),
        ([("START", PULL_LOG)], None),
        ([("STATUS", "Pulling artifact 051a569e")], None),
        ([("INFO", "Pulled artifact 051a569e")], None),
        # The INFO or WARNING line before the end says why; the last line wins.
        ([("INFO", "does not have it"), ("SKIPPED", "Pull")], (FAILED, "INFO    does not have it")),
        ([("WARNING", "cannot connect"), ("FAILURE", "x")], (FAILED, "WARNING cannot connect")),
        ([("INFO", "first"), ("WARNING", "second"), ("SKIPPED", "Pull")], (FAILED, "WARNING second")),
        # A retry that succeeds, and a pull that fails after one that worked.
        ([("FAILURE", "Try #1"), ("SUCCESS", PULL_LOG)], (SUCCEEDED, "SUCCESS " + PULL_LOG)),
        ([("SUCCESS", PULL_LOG), ("SKIPPED", "Pull")], (FAILED, "SKIPPED Pull")),
    ],
)
def test_parse_log_pull_outcomes(tmp_path, lines, expected):
    text = "".join(_line("pull", "a.bst", f"{action:<7} {message}") for action, message in lines)
    built, pulls, _ = _parse(tmp_path, text)
    assert built == set()
    if expected is None:
        assert pulls == {}
    else:
        outcome, line = expected
        assert list(pulls) == ["a.bst"]
        assert pulls["a.bst"][0] == outcome
        assert pulls["a.bst"][1].endswith(line)


def test_parse_log_keeps_the_reason_of_one_element_to_that_element(tmp_path):
    text = _line("pull", "a.bst", "INFO    a is gone") + _line("pull", "b.bst", "SKIPPED Pull")
    _, pulls, _ = _parse(tmp_path, text)
    assert pulls["b.bst"][1].endswith("SKIPPED Pull")
    assert "a is gone" not in pulls["b.bst"][1]


def test_parse_log_strips_colour_codes_and_line_ends(tmp_path):
    line = _line("pull", "a.bst", "SKIPPED Pull").rstrip("\n")
    _, pulls, _ = _parse(tmp_path, "\x1b[31m" + line + "\x1b[0m\r\n")
    assert pulls["a.bst"] == (FAILED, line)


def test_parse_log_ignores_lines_that_are_not_tasks(tmp_path):
    text = "Pull Queue: processed 1\n" + _line("fetch", "a.bst", "SUCCESS " + PULL_LOG)
    text += _line("pull", "a.bst", "SUCCESS " + BUILD_LOG)
    built, pulls, _ = _parse(tmp_path, text)
    assert built == set()
    assert list(pulls) == ["a.bst"]


@pytest.mark.parametrize(
    "line, sampled",
    [
        ("something about a pull", True),
        ("PULL went wrong", True),
        ("  Pull Queue: processed 3, skipped 0", False),
        ("Pull Queue: processed 3", False),
        ("x Pull Queue: processed 3", True),
        ("[00:00:01] WARNING Failed to initialize remote https://cache.example", True),
        ("nothing to see", False),
        ("", False),
    ],
)
def test_parse_log_samples_odd_lines(tmp_path, line, sampled):
    _, _, samples = _parse(tmp_path, line + "\n")
    assert samples == ([line] if sampled else [])


def test_parse_log_samples_at_most_ten_lines(tmp_path):
    text = "".join(f"odd pull {n}\n" for n in range(15))
    _, _, samples = _parse(tmp_path, text)
    assert samples == [f"odd pull {n}" for n in range(10)]


def _log(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    return path


def _pulled(element, outcome):
    return {FAILED: pull_lost, SUCCEEDED: pull_ok, NO_LINE: lambda _: ""}[outcome](element)


@pytest.mark.parametrize("first", cpp.OUTCOMES)
@pytest.mark.parametrize("second", cpp.OUTCOMES)
def test_collect_keeps_the_outcome_that_comes_first_in_outcomes(tmp_path, first, second):
    """One element built by two final jobs (base and variant) is one row: a
    failed pull wins over a pull that worked, and that over no pull line."""
    logs = [
        _log(tmp_path, "one.log", _pulled("a.bst", first) + build("a.bst")),
        _log(tmp_path, "two.log", _pulled("a.bst", second) + build("a.bst")),
    ]
    expected = cpp.OUTCOMES[min(cpp.OUTCOMES.index(first), cpp.OUTCOMES.index(second))]
    for order in (logs, logs[::-1]):
        rows, _, _ = cpp.collect(order)
        assert list(rows) == ["a.bst"]
        assert rows["a.bst"][0] == expected


def test_collect_names_the_log_and_line_of_the_winning_outcome(tmp_path):
    ok = _log(tmp_path, "ok.log", pull_ok("a.bst") + build("a.bst"))
    lost = _log(tmp_path, "lost.log", pull_lost("a.bst") + build("a.bst"))
    for order in ((ok, lost), (lost, ok)):
        rows, _, _ = cpp.collect(order)
        outcome, log, line = rows["a.bst"]
        assert (outcome, log) == (FAILED, "lost.log")
        assert "does not have artifact" in line
    # Equal outcomes: the first log stays.
    other = _log(tmp_path, "other.log", pull_ok("a.bst") + build("a.bst"))
    assert cpp.collect((ok, other))[0]["a.bst"][1] == "ok.log"
    assert cpp.collect((other, ok))[0]["a.bst"][1] == "other.log"


def test_collect_counts_pulls_and_rows_across_logs(tmp_path):
    one = _log(tmp_path, "one.log", pull_ok("a.bst") + build("a.bst") + pull_ok("pulled-only.bst"))
    two = _log(tmp_path, "two.log", build("b.bst") + pull_lost("c.bst"))
    rows, pull_results, _ = cpp.collect([one, two])
    assert sorted(rows) == ["a.bst", "b.bst"]
    assert rows["b.bst"] == (NO_LINE, "two.log", "")
    assert pull_results == 3
    assert cpp.collect([]) == ({}, 0, [])


def test_collect_keeps_ten_samples_of_all_logs(tmp_path):
    one = _log(tmp_path, "one.log", "".join(f"odd pull {n}\n" for n in range(6)))
    two = _log(tmp_path, "two.log", "".join(f"odd pull {n}\n" for n in range(6, 12)))
    _, _, samples = cpp.collect([one, two])
    assert samples == [f"odd pull {n}" for n in range(10)]


def _rows(**outcomes):
    return {f"{n}.bst": (o, "x.log", "") for n, o in outcomes.items()}


PLAN_FILES = [Path("plan-artifacts.txt")]
LOGS = [Path("x.log")]
NO_PLAN_FILE = "no plan-artifacts.txt: the artifact is gone, or the run planned without asking the remotes"


@pytest.mark.parametrize(
    "plan_files, plan, logs, rows, pulls, reason",
    [
        # The first missing piece is the one named.
        ([], {}, [], {}, 0, NO_PLAN_FILE),
        ([], {"a.bst": "available"}, LOGS, _rows(a=FAILED), 1, NO_PLAN_FILE),
        (PLAN_FILES, {}, [], {}, 0, "plan-artifacts.txt has no element lines"),
        (PLAN_FILES, {"a.bst": "available"}, [], {}, 0, "no final log: the artifact is missing or expired"),
        (PLAN_FILES, {"a.bst": "available"}, LOGS, {}, 0, "the final logs show no element build"),
        (PLAN_FILES, {"a.bst": "available"}, LOGS, _rows(a=NO_LINE), 0, "the final logs have no pull result line"),
        (
            PLAN_FILES, {"a.bst": "available"}, LOGS, _rows(b=FAILED), 1,
            "none of the elements that were built is in the plan",
        ),
    ],
)
def test_decide_names_what_is_missing(plan_files, plan, logs, rows, pulls, reason):
    assert cpp.decide(plan_files, plan, logs, rows, pulls) == ("inconclusive", reason)


def test_decide_needs_one_built_element_in_the_plan_not_all():
    plan = {"a.bst": "available"}
    verdict, _ = cpp.decide(PLAN_FILES, plan, LOGS, _rows(a=SUCCEEDED, b=FAILED), 2)
    assert verdict == "pulls-not-the-cause"


@pytest.mark.parametrize("state", ["available", "not cached", "cached", "failed"])
def test_decide_any_plan_state_is_in_the_plan(state):
    verdict, _ = cpp.decide(PLAN_FILES, {"a.bst": state}, LOGS, _rows(a=SUCCEEDED), 1)
    assert verdict != "inconclusive"


@pytest.mark.parametrize(
    "plan, rows, verdict, reason",
    [
        (
            {"a": "available", "b": "available", "c": "available"},
            _rows(a=FAILED, b=FAILED, c=SUCCEEDED),
            "pulls-failed",
            "2 of the 3 elements that were built were listed as available, and their pull did not deliver them",
        ),
        # A failed pull wins over a missing pull line.
        (
            {"a": "available", "b": "available"},
            _rows(a=FAILED, b=NO_LINE),
            "pulls-failed",
            "1 of the 2 elements that were built were listed as available, and their pull did not deliver them",
        ),
        (
            {"a": "available", "b": "available", "c": "available"},
            _rows(a=NO_LINE, b=NO_LINE, c=SUCCEEDED),
            "inconclusive",
            "2 elements listed as available have no pull result line",
        ),
        (
            {"a": "available", "b": "available"},
            _rows(a=SUCCEEDED, b=SUCCEEDED),
            "pulls-not-the-cause",
            "no element listed as available was built after a pull that did not deliver it",
        ),
        # Only `available` counts; the other states and elements outside the plan do not.
        (
            {"a": "available", "b": "not cached", "c": "cached", "d": "failed"},
            _rows(a=SUCCEEDED, b=FAILED, c=FAILED, d=FAILED, e=FAILED),
            "pulls-not-the-cause",
            "no element listed as available was built after a pull that did not deliver it",
        ),
        (
            {"a": "available", "b": "not cached", "c": "cached", "d": "failed"},
            _rows(a=SUCCEEDED, b=NO_LINE, c=NO_LINE, d=NO_LINE, e=NO_LINE),
            "pulls-not-the-cause",
            "no element listed as available was built after a pull that did not deliver it",
        ),
        (
            {"a": "available", "b": "not cached", "c": "cached", "d": "failed"},
            _rows(a=FAILED, b=FAILED, c=FAILED, d=FAILED, e=FAILED),
            "pulls-failed",
            "1 of the 5 elements that were built were listed as available, and their pull did not deliver them",
        ),
    ],
)
def test_decide_verdicts_count_only_elements_listed_as_available(plan, rows, verdict, reason):
    plan = {f"{n}.bst": state for n, state in plan.items()}
    assert cpp.decide(PLAN_FILES, plan, LOGS, rows, 1) == (verdict, reason)


def test_find_returns_sorted_regular_files_only(tmp_path):
    (tmp_path / "b" / "deep").mkdir(parents=True)
    (tmp_path / "a").mkdir()
    for name in ("b/deep/two.log", "a/one.log", "z.log", "a/other.txt"):
        (tmp_path / name).write_text("x")
    (tmp_path / "dir.log").mkdir()
    assert cpp.find(tmp_path, "*.log") == sorted([tmp_path / n for n in ("a/one.log", "b/deep/two.log", "z.log")])
    assert cpp.find(tmp_path, "other.txt") == [tmp_path / "a" / "other.txt"]
    assert cpp.find(tmp_path / "absent", "*.log") == []


def test_find_skips_symlinks_to_files_dangling_links_and_linked_directories(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.log").write_text("x")
    (outside / "real.log").write_text("x")
    found = tmp_path / "found"
    found.mkdir()
    (found / "real.log").write_text("x")
    (found / "link.log").symlink_to(outside / "secret.log")
    (found / "dangling.log").symlink_to(outside / "missing.log")
    (found / "linked-dir").symlink_to(outside, target_is_directory=True)
    assert cpp.find(found, "*.log") == [found / "real.log"]


def test_a_symlinked_log_is_not_read(tmp_path):
    secret = tmp_path / "secret.log"
    secret.write_text(pull_lost(f"{BOOT}gcc.bst") + build(f"{BOOT}gcc.bst"))
    (tmp_path / "plan").mkdir()
    (tmp_path / "plan" / "plan-artifacts.txt").write_text(PLAN)
    (tmp_path / "final").mkdir()
    (tmp_path / "final" / "build-final.log").symlink_to(secret)
    outputs = _main(tmp_path)
    assert outputs["artifact_name"] == "compare-run-inconclusive"
    assert "no final log" in (tmp_path / "out" / "report.md").read_text()


def test_a_symlinked_plan_file_is_not_read(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text(PLAN)
    (tmp_path / "plan").mkdir()
    (tmp_path / "plan" / "plan-artifacts.txt").symlink_to(secret)
    (tmp_path / "final").mkdir()
    (tmp_path / "final" / "build-final.log").write_text(pull_lost(f"{BOOT}gcc.bst") + build(f"{BOOT}gcc.bst"))
    outputs = _main(tmp_path)
    assert outputs["artifact_name"] == "compare-run-inconclusive"
    assert "no plan-artifacts.txt" in (tmp_path / "out" / "report.md").read_text()


def test_command_line_runs_in_isolated_mode(tmp_path):
    (tmp_path / "plan").mkdir()
    (tmp_path / "final").mkdir()
    (tmp_path / "plan" / "plan-artifacts.txt").write_text(PLAN)
    (tmp_path / "final" / "build-final.log").write_text(pull_lost(f"{BOOT}gcc.bst") + build(f"{BOOT}gcc.bst"))
    outputs = _run(
        "compare_plan_pulls.py", "--run-id", "7", "--plan", tmp_path / "plan", "--final-logs", tmp_path / "final",
        "--build-logs", tmp_path / "absent", "--notes", tmp_path / "notes.txt", "--out", tmp_path / "out",
    )
    assert outputs["artifact_name"] == "compare-run-pulls-failed"
    assert outputs["notice"].startswith("run 7: pulls-failed;")
    assert (tmp_path / "out" / "elements.tsv").is_file()


def test_notice_counts_only_elements_listed_as_available(tmp_path):
    plan = (
        f"available {BOOT}a.bst\navailable {BOOT}b.bst\navailable c.bst\navailable d.bst\n"
        "not cached e.bst\ncached f.bst\nfailed g.bst\n"
    )
    log = ""
    for name, outcome in (
        (f"{BOOT}a.bst", FAILED), (f"{BOOT}b.bst", SUCCEEDED), ("c.bst", SUCCEEDED), ("d.bst", NO_LINE),
        ("e.bst", FAILED), ("f.bst", FAILED), ("g.bst", NO_LINE), ("h.bst", FAILED),
    ):
        log += _pulled(name, outcome) + build(name)
    outputs, _ = compare(tmp_path, plan, {"build-final.log": log})
    assert outputs["notice"] == (
        "run 123: pulls-failed; the final job built 8 elements (2 bootstrap); "
        "4 were listed as available: pull failed for 1, succeeded for 2, no pull line for 1"
    )


def test_elements_tsv_orders_by_plan_state_outcome_bootstrap_and_name(tmp_path):
    plan = "available 0z.bst\navailable 0y.bst\navailable s.bst\navailable t.bst\n"
    plan += f"not cached n.bst\ncached c.bst\nfailed f.bst\navailable {BOOT}b.bst\navailable {BOOT}a.bst\n"
    log = ""
    for name, outcome in (
        ("0z.bst", FAILED), ("0y.bst", FAILED), ("s.bst", SUCCEEDED), ("t.bst", NO_LINE), ("n.bst", FAILED),
        ("c.bst", FAILED), ("f.bst", FAILED), ("o.bst", FAILED), (f"{BOOT}b.bst", FAILED), (f"{BOOT}a.bst", FAILED),
    ):
        log += _pulled(name, outcome) + build(name)
    compare(tmp_path, plan, {"build-final.log": log})
    rows = (tmp_path / "out" / "elements.tsv").read_text().splitlines()
    assert rows[0] == "element\tplan\tpull\tlog\tline"
    assert [r.split("\t")[0] for r in rows[1:]] == [
        f"{BOOT}a.bst", f"{BOOT}b.bst", "0y.bst", "0z.bst", "s.bst", "t.bst", "n.bst", "c.bst", "f.bst", "o.bst",
    ]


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


@pytest.mark.parametrize("missing", ["run-id", "plan", "final-logs", "build-logs", "notes", "out"])
def test_every_option_is_required(tmp_path, missing):
    options = {name: str(tmp_path) for name in ("run-id", "plan", "final-logs", "build-logs", "notes", "out")}
    del options[missing]
    argv = ["compare_plan_pulls.py"] + [part for name, value in options.items() for part in (f"--{name}", value)]
    with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()) as err:
        with pytest.raises(SystemExit) as exit_info:
            cpp.main()
    assert exit_info.value.code == 2
    assert f"--{missing}" in err.getvalue()


def test_help_is_the_module_docstring(capsys):
    with mock.patch.object(sys, "argv", ["compare_plan_pulls.py", "--help"]), pytest.raises(SystemExit) as exit_info:
        cpp.main()
    assert exit_info.value.code == 0
    assert "Verdicts:\n  pulls-failed         the final job built elements" in capsys.readouterr().out


def test_report_lists_what_was_built_and_what_was_not_counted(tmp_path):
    plan = f"available {BOOT}gcc.bst\navailable x.bst\nnot cached y.bst\n"
    log = pull_lost(f"{BOOT}gcc.bst") + build(f"{BOOT}gcc.bst") + pull_ok("x.bst") + build("x.bst") + build("y.bst")
    log += "pull went `wrong`\n"
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "core.log").write_text(build(f"{BOOT}gcc.bst") + build("z.bst") + build("y.bst"))
    (tmp_path / "plan").mkdir()
    (tmp_path / "final").mkdir()
    (tmp_path / "plan" / "plan-artifacts.txt").write_text(plan)
    (tmp_path / "final" / "base.log").write_text(log)
    (tmp_path / "final" / "retro.log").write_text(build("w.bst"))
    (tmp_path / "notes.txt").write_text("first note\n\n::second:: note\n")
    argv = [
        "x", "--run-id", "9::`", "--plan", tmp_path / "plan", "--final-logs", tmp_path / "final",
        "--build-logs", tmp_path / "build", "--notes", tmp_path / "notes.txt", "--out", tmp_path / "deep" / "out",
    ]
    with mock.patch.object(sys, "argv", list(map(str, argv))), contextlib.redirect_stdout(io.StringIO()):
        cpp.main()
        # A second run into the same directory is fine.
        cpp.main()
    report = (tmp_path / "deep" / "out" / "report.md").read_text()
    row = "| {} | {} | {} | {} |"
    assert report == "\n".join(
        [
            "## Plan and pulls of run 9: :': pulls-failed",
            "",
            "1 of the 4 elements that were built were listed as available, and their pull did not deliver them.",
            "",
            "Final logs read: base.log, retro.log. Elements in the plan: 3.",
            "",
            "**All elements: 4 built**",
            "",
            "| Plan state | failed or not available | succeeded | no pull line |",
            "|---|---|---|---|",
            row.format("available", 1, 1, 0),
            row.format("not cached", 0, 0, 1),
            row.format("cached", 0, 0, 0),
            row.format("failed", 0, 0, 0),
            row.format("not in plan", 0, 0, 1),
            "",
            f"**{BOOT}: 1 built**",
            "",
            "| Plan state | failed or not available | succeeded | no pull line |",
            "|---|---|---|---|",
            row.format("available", 1, 0, 0),
            row.format("not cached", 0, 0, 0),
            row.format("cached", 0, 0, 0),
            row.format("failed", 0, 0, 0),
            row.format("not in plan", 0, 0, 0),
            "",
            "Also built by a core or chunk job of the run: 2.",
            "",
            "Elements built (first 4 of 4; all are in elements.tsv):",
            "",
            f"- `{BOOT}gcc.bst`: plan available, pull failed or not available (base.log)",
            "  - `" + _line("pull", f"{BOOT}gcc.bst", "INFO    Remote (https://cache.example:11001) does not have "
                          "artifact 051a569e cached").rstrip("\n") + "`",
            "- `x.bst`: plan available, pull succeeded (base.log)",
            "  - `" + _line("pull", "x.bst", "SUCCESS " + PULL_LOG, "00:00:00").rstrip("\n") + "`",
            "- `y.bst`: plan not cached, pull no pull line (base.log)",
            "- `w.bst`: plan not in plan, pull no pull line (retro.log)",
            "",
            "Lines about pulls or remotes that this script does not count:",
            "",
            "- `pull went 'wrong'`",
            "",
            "Download:",
            "",
            "- `first note`",
            "- `: :second: : note`",
            "",
        ]
    )
    tsv = (tmp_path / "deep" / "out" / "elements.tsv").read_text().splitlines()
    assert tsv[-1] == "w.bst\tnot in plan\tno pull line\tretro.log\t"


def test_report_without_logs_says_none_and_missing_notes_are_skipped(tmp_path):
    (tmp_path / "plan").mkdir()
    (tmp_path / "final").mkdir()
    argv = [
        "x", "--run-id", " ", "--plan", tmp_path / "plan", "--final-logs", tmp_path / "final",
        "--build-logs", tmp_path / "build", "--notes", tmp_path / "absent.txt", "--out", tmp_path / "out",
    ]
    out = io.StringIO()
    with mock.patch.object(sys, "argv", list(map(str, argv))), contextlib.redirect_stdout(out):
        cpp.main()
    assert out.getvalue().splitlines() == [
        "artifact_name=compare-run-inconclusive",
        "notice=run unknown: inconclusive; the final job built 0 elements (0 bootstrap); "
        "0 were listed as available: pull failed for 0, succeeded for 0, no pull line for 0",
    ]
    report = (tmp_path / "out" / "report.md").read_text()
    assert report.startswith("## Plan and pulls of run unknown: inconclusive\n\nno plan-artifacts.txt: ")
    assert "Final logs read: none. Elements in the plan: 0.\n" in report
    assert "Elements built" not in report
    assert "Also built" not in report
    assert "Download" not in report
    assert (tmp_path / "out" / "elements.tsv").read_text() == "element\tplan\tpull\tlog\tline\n"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("plain", "plain"),
        ("  padded \t", "padded"),
        ("\x1b[31mred\x1b[0m text", "red text"),
        ("a\x00b\x07c\nd", "a b c d"),
        ("`code`", "'code'"),
        ("::error::x", ": :error: :x"),
        ("##[group]x", "# #[group]x"),
        ("::::", ": : : :"),
        ("#::#[", "#: :#["),
        ("x" * 400, "x" * 300),
        ("y" * 300, "y" * 300),
    ],
)
def test_clean_makes_downloaded_text_printable_and_inert(text, expected):
    assert cpp.clean(text) == expected


def test_read_lines_keeps_trailing_text_and_replaces_bad_bytes(tmp_path):
    path = tmp_path / "x.log"
    path.write_bytes(b"ends in X \r\nXX\n\x1b[1mbold\x1b[0m \xff \xc3\xa9 \n\r\nlast")
    assert list(cpp.read_lines(path)) == ["ends in X ", "XX", "bold \ufffd \u00e9 ", "", "last"]
