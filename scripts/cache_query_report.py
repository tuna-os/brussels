#!/usr/bin/env python3
"""Report one run of bst-ci's bst_parallel_query.py (#460).

    python3 -I scripts/cache_query_report.py --stdout FILE --stderr FILE
        --exit-code N --seconds N --limit-minutes N --out DIR

Reads the output of `bst_parallel_query.py ... artifact show --deps all` and
writes report.md to --out. Prints `artifact_name=`, `notice=` and `ok=` for
$GITHUB_OUTPUT. An empty --exit-code means that the query did not end.
"""

import argparse
import re
from collections import Counter
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")
# The states of `bst artifact show`, as in graph_plan.py of tuna-os/bst-ci.
STATE_LINE = re.compile(r"^\s*(available|not cached|cached|failed)\s+(\S+\.bst)\s*$")
UNPULLABLE = re.compile(r"(\S+\.bst) is listed but cannot be pulled")
# bst_parallel_query.py says this when it can only ask the remotes' index.
NO_CONTENT_CHECK = "cannot check artifact content"
QUERY_TIME = re.compile(r"^\[[^]]*\]\[([0-9:]+)\].*\] SUCCESS Querying remotes for cached status")
MAX_LISTED = 50
TAIL = 20


def clean(text):
    """No control characters, runner workflow commands or code span ends."""
    text = "".join(c if c.isprintable() else " " for c in text).strip()
    while "::" in text or "##[" in text:
        text = text.replace("::", ": :").replace("##[", "# #[")
    return text.replace("`", "'")[:300]


def read(path):
    return ANSI.sub("", path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else ""


def unpullable(stderr, elements):
    """Names that the wrapper could not pull. Its threads can print on one
    line, which joins a name to the text before it; the names on stdout tell
    where it starts."""
    names = set()
    for name in UNPULLABLE.findall(stderr):
        if name not in elements:
            name = max((e for e in elements if name.endswith(e)), key=len, default=name)
        names.add(name)
    return sorted(names)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stdout", type=Path, required=True)
    parser.add_argument("--stderr", type=Path, required=True)
    parser.add_argument("--exit-code", required=True)
    parser.add_argument("--seconds", required=True)
    parser.add_argument("--limit-minutes", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    stderr = read(args.stderr)
    states = {m.group(2): m.group(1) for m in map(STATE_LINE.match, read(args.stdout).splitlines()) if m}
    count = Counter(states.values())
    lost = unpullable(stderr, states)
    ran = args.exit_code != "" and args.seconds != ""
    checked = NO_CONTENT_CHECK not in stderr
    answered = ran and args.exit_code == "0" and bool(states)

    if ran:
        share = int(args.seconds) / (args.limit_minutes * 60)
        time = f"{args.seconds} s, {share:.1%} of the {args.limit_minutes}-minute limit of the planning job"
    if not ran:
        name, notice = "query-caches-not-run", "the query did not run, or did not end"
    elif not answered:
        name = f"query-caches-failed-{args.seconds}s"
        notice = f"the query failed (exit code {args.exit_code}, {len(states)} elements) after {time}"
    elif not checked:
        name = f"query-caches-unchecked-{args.seconds}s"
        notice = f"{len(states)} elements, {count['available']} listed, content not checked; {time}"
    else:
        name = f"query-caches-{len(lost)}unpullable-{args.seconds}s"
        notice = (
            f"{len(states)} elements, {count['available']} available, "
            f"{len(lost)} listed but cannot be pulled; {time}"
        )

    report = ["## Remote cache query", "", f"{notice}.", ""]
    report += ["The time includes the download of the junction sources: this job restores no source cache.", ""]
    for line in stderr.splitlines():
        if m := QUERY_TIME.match(line):
            report += [f"BuildStream's time for the remote checks alone: {m.group(1)}.", ""]
    if states:
        report += ["| State | Elements |", "|---|---|", *(f"| {s} | {n} |" for s, n in sorted(count.items())), ""]
    if lost:
        report += [f"Listed but cannot be pulled (first {min(len(lost), MAX_LISTED)} of {len(lost)}):", ""]
        report += [*(f"- {clean(e)}" for e in lost[:MAX_LISTED]), ""]
    notes = [line for line in stderr.splitlines() if line.startswith("bst_parallel_query:")]
    if not answered:
        notes += stderr.splitlines()[-TAIL:]
    notes = [clean(line) for line in notes if line.strip()]
    if notes:
        report += ["From stderr:", "", *(f"- `{line}`" for line in notes)]

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"artifact_name={name}")
    print(f"notice={notice}")
    print(f"ok={'true' if answered and checked else 'false'}")


if __name__ == "__main__":
    main()
