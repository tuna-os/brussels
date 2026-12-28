"""Property tests for the parsers of downloaded CI and BuildStream logs (#489).

Their input is data from a workflow run, so no line may crash them, and what
compare_plan_pulls.py prints must not be able to act as markup or as a runner
workflow command.
"""

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("hypothesis")

from hypothesis import example, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from tools.bst_dashboard import State, parse_line  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "compare_plan_pulls.py"
spec = importlib.util.spec_from_file_location("scripts.compare_plan_pulls", SCRIPT)
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)

BOUNDED = settings(max_examples=200, deadline=None, database=None)

# Pieces of real log lines: random text alone seldom gets past a regex.
TOKENS = (
    "[08:16:07]", "[--:--:--]", "[051a569e]", "[   pull:a.bst]", "[  build:b/c.bst ]", " ", "    ", ":", "::",
    "##[", "#", "[", "]", "`", "\x1b[31m", "\x1b", "\x00", "\n", "\r",
    "START ", "STATUS ", "INFO ", "WARNING ", "SUCCESS ", "FAILURE ", "SKIPPED ", "BUG ",
    "Pull", "Build", " Queue: ", "processed ", "skipped ", "failed ", ", ", "Total:", "[1/2]",
    "Pipeline Summary", "=== Build started at ", "Tue Apr 22 03:00:00 IST 2026", " ===",
    "a/b-build.20261222-081607.log", "/root/.cache/buildstream/logs/", "x.bst:", "available ", "not cached ",
)
# Runs past 4300 digits are where int() starts to raise.
NUMBERS = st.builds(lambda digit, count: digit * count, st.sampled_from("019"), st.sampled_from((1, 19, 5000)))
LINES = st.lists(st.one_of(st.sampled_from(TOKENS), NUMBERS, st.text(max_size=8)), max_size=12).map("".join)
# Arbitrary bytes, and token-shaped bytes that reach past the line regexes.
CONTENT = st.one_of(
    st.binary(max_size=500),
    st.lists(st.one_of(LINES.map(str.encode), st.binary(max_size=8)), max_size=12).map(b"\n".join),
)


@BOUNDED
@example(["  Total: " + "9" * 5000])
@example(["  Build Queue: processed 1, skipped 0, failed " + "9" * 5000])
@given(st.lists(st.one_of(LINES, st.text()), max_size=20))
def test_parse_line_never_raises_and_counters_stay_non_negative(lines):
    state = State()
    for line in lines:
        parse_line(line, state)
        for name in ("pulled", "success_count", "failure_count", "cached_count", "total_elements"):
            assert getattr(state, name) >= 0, name


@BOUNDED
@example(":::: ##[##[group] `x`")
@example(":\x1b[0m: #\x1b[0m#[error]")
@given(st.one_of(LINES, st.text()))
def test_clean_output_is_inert(text):
    out = compare.clean(text)
    assert "::" not in out
    assert "##[" not in out
    assert "`" not in out
    assert all(c.isprintable() for c in out)


@pytest.fixture(scope="module")
def log_file(tmp_path_factory):
    return tmp_path_factory.mktemp("fuzz") / "final.log"


@BOUNDED
@given(content=CONTENT)
def test_line_readers_never_raise_on_arbitrary_bytes(log_file, content):
    log_file.write_bytes(content)
    for line in compare.read_lines(log_file):
        compare.PLAN_LINE.match(line)
    compare.parse_log(log_file)
    compare.collect([log_file])
