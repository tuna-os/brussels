#!/usr/bin/env python3
"""Compare a run's build plan with what its final job pulled and built (#460).

    python3 -I scripts/compare_plan_pulls.py --run-id ID --plan DIR
        --final-logs DIR --build-logs DIR --notes FILE --out DIR

--plan holds plan-artifacts.txt, --final-logs every log of build_final (base
and variant), --build-logs the logs of the core and chunk jobs, --notes what
the download said. The files come from a workflow run: they are data, and
nothing in them is run. Writes report.md and elements.tsv to --out and prints
`artifact_name=` and `notice=` for $GITHUB_OUTPUT.

Verdicts:
  pulls-failed         the final job built elements that the plan had listed
                       as available, after their pull delivered nothing
  pulls-not-the-cause  every such element was pulled, or none was listed
  inconclusive         data is missing; the report says which

The log format is that of BuildStream 2.8 with the message-format of
buildstream-ci.conf. A pull task ends in one of (_scheduler/jobs/job.py):
    [time][elapsed][key][    pull:ELEMENT ] SUCCESS <path>-pull.<time>.log
    [time][elapsed][key][    pull:ELEMENT ] SKIPPED Pull
    [time][elapsed][key][    pull:ELEMENT ] FAILURE <message>
SKIPPED is the end for an artifact that no remote lists and also for one that
is listed but has lost a blob (PullQueue._pull_or_skip).
"""

import argparse
import re
from collections import Counter
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")
# The states of `bst artifact show`, as in graph_plan.py of tuna-os/bst-ci.
PLAN_LINE = re.compile(r"^\s*(available|not cached|cached|failed)\s+(\S+\.bst)\s*$")
TASK_LINE = re.compile(r"^\[[^]]*\]\[[^]]*\]\[[^]]*\]\[\s*(build|pull):(\S+)\s*\]\s+([A-Z]+)\s+(.*)$")
TASK_LOG = re.compile(r"\S+-(?:build|pull)\.[0-9-]+\.log\s*$")
REMOTE_WARNING = re.compile(r"WARNING Failed to initialize remote")

BOOTSTRAP = "freedesktop-sdk.bst:bootstrap/"
FAILED, SUCCEEDED, NO_LINE = "failed or not available", "succeeded", "no pull line"
OUTCOMES = (FAILED, SUCCEEDED, NO_LINE)
STATES = ("available", "not cached", "cached", "failed", "not in plan")
MAX_LISTED = 50
MAX_SAMPLES = 10


def clean(text):
    """Make downloaded text safe to print: no control characters, no runner
    workflow commands (`::x::`, `##[x]`), no end of a code span."""
    text = "".join(c if c.isprintable() else " " for c in ANSI.sub("", text)).strip()
    while "::" in text or "##[" in text:
        text = text.replace("::", ": :").replace("##[", "# #[")
    return text.replace("`", "'")[:300]


def read_lines(path):
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            yield ANSI.sub("", line).rstrip("\r\n")


def find(directory, pattern):
    """Regular files below `directory`; none when it does not exist."""
    return [p for p in sorted(directory.rglob(pattern)) if p.is_file() and not p.is_symlink()]


def parse_log(path):
    """Return ({built element}, {element: (pull outcome, log line)}, samples).

    An element counts as built when its build task started: a job that hit its
    time limit had no artifact for that element either."""
    built, pulls, reason, samples = set(), {}, {}, []
    for line in read_lines(path):
        m = TASK_LINE.match(line)
        if not m:
            odd = "pull" in line.lower() and not re.match(r"\s*Pull Queue:", line)
            if (odd or REMOTE_WARNING.search(line)) and len(samples) < MAX_SAMPLES:
                samples.append(line)
            continue
        task, element, action, message = m.groups()
        has_log = bool(TASK_LOG.match(message))
        if task == "build":
            if action == "FAILURE" or (action in ("START", "SUCCESS") and has_log):
                built.add(element)
        elif action in ("INFO", "WARNING"):
            # Says why the pull is about to end without the artifact.
            reason[element] = line
        elif action in ("SKIPPED", "FAILURE", "BUG"):
            pulls[element] = (FAILED, reason.get(element, line))
        elif action == "SUCCESS" and has_log:
            pulls[element] = (SUCCEEDED, line)
    return built, pulls, samples


def collect(logs):
    """Merge the final logs: ({element: (outcome, log name, line)}, number of
    pull results, samples). The outcome is that of the log that built it."""
    rows, pull_results, samples = {}, 0, []
    for path in logs:
        built, pulls, odd = parse_log(path)
        pull_results += len(pulls)
        samples += odd
        for element in built:
            outcome, line = pulls.get(element, (NO_LINE, ""))
            row = (outcome, path.name, line)
            if element not in rows or OUTCOMES.index(outcome) < OUTCOMES.index(rows[element][0]):
                rows[element] = row
    return rows, pull_results, samples[:MAX_SAMPLES]


def decide(plan_files, plan, logs, rows, pull_results):
    """Return (verdict, reason)."""
    missing = None  # pragma: no mutate  (None and "" are both "nothing missing")
    if not plan_files:
        missing = "no plan-artifacts.txt: the artifact is gone, or the run planned without asking the remotes"
    elif not plan:
        missing = "plan-artifacts.txt has no element lines"
    elif not logs:
        missing = "no final log: the artifact is missing or expired"
    elif not rows:
        missing = "the final logs show no element build"
    elif not pull_results:
        missing = "the final logs have no pull result line"
    elif not any(element in plan for element in rows):
        missing = "none of the elements that were built is in the plan"
    if missing:
        return "inconclusive", missing

    listed = Counter(row[0] for element, row in rows.items() if plan.get(element) == "available")
    if listed[FAILED]:
        return "pulls-failed", (
            f"{listed[FAILED]} of the {len(rows)} elements that were built were listed as available, "
            "and their pull did not deliver them"
        )
    if listed[NO_LINE]:
        return "inconclusive", f"{listed[NO_LINE]} elements listed as available have no pull result line"
    return "pulls-not-the-cause", "no element listed as available was built after a pull that did not deliver it"


def table(title, plan, rows):
    counts = Counter((plan.get(element, "not in plan"), row[0]) for element, row in rows.items())
    lines = [f"**{title}: {len(rows)} built**", "", "| Plan state | " + " | ".join(OUTCOMES) + " |", "|---|---|---|---|"]
    for state in STATES:
        cells = [str(counts[state, outcome]) for outcome in OUTCOMES]
        lines.append(f"| {state} | " + " | ".join(cells) + " |")
    return [*lines, ""]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--final-logs", type=Path, required=True)
    parser.add_argument("--build-logs", type=Path, required=True)
    parser.add_argument("--notes", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    plan = {}
    plan_files = find(args.plan, "plan-artifacts.txt")
    for path in plan_files:
        plan.update((m.group(2), m.group(1)) for m in map(PLAN_LINE.match, read_lines(path)) if m)
    logs = find(args.final_logs, "*.log")
    rows, pull_results, samples = collect(logs)
    verdict, reason = decide(plan_files, plan, logs, rows, pull_results)

    bootstrap = {element: row for element, row in rows.items() if BOOTSTRAP in element}
    listed = Counter(row[0] for element, row in rows.items() if plan.get(element) == "available")
    run_id = clean(args.run_id) or "unknown"
    notice = (
        f"run {run_id}: {verdict}; the final job built {len(rows)} elements ({len(bootstrap)} bootstrap); "
        f"{sum(listed.values())} were listed as available: pull failed for {listed[FAILED]}, "
        f"succeeded for {listed[SUCCEEDED]}, no pull line for {listed[NO_LINE]}"
    )

    report = [f"## Plan and pulls of run {run_id}: {verdict}", "", f"{reason}.", ""]
    report += [f"Final logs read: {', '.join(clean(p.name) for p in logs) or 'none'}. Elements in the plan: {len(plan)}.", ""]
    report += table("All elements", plan, rows) + table(BOOTSTRAP, plan, bootstrap)
    build_logs = find(args.build_logs, "*.log")
    if build_logs:
        planned = set().union(*(parse_log(path)[0] for path in build_logs))
        report += [f"Also built by a core or chunk job of the run: {len(planned & set(rows))}.", ""]

    def order(element):
        state = STATES.index(plan.get(element, "not in plan"))
        return state, OUTCOMES.index(rows[element][0]), BOOTSTRAP not in element, element

    ordered = sorted(rows, key=order)
    if ordered:
        report += [f"Elements built (first {min(len(ordered), MAX_LISTED)} of {len(ordered)}; all are in elements.tsv):", ""]
    for element in ordered[:MAX_LISTED]:
        outcome, log, line = rows[element]
        report.append(f"- `{clean(element)}`: plan {plan.get(element, 'not in plan')}, pull {outcome} ({clean(log)})")
        if line:
            report.append(f"  - `{clean(line)}`")
    for title, lines in (
        ("Lines about pulls or remotes that this script does not count:", samples),
        ("Download:", list(read_lines(args.notes))[:MAX_LISTED] if args.notes.is_file() else []),
    ):
        lines = [clean(line) for line in lines if line.strip()]
        if lines:
            report += ["", title, "", *(f"- `{line}`" for line in lines)]

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    with (args.out / "elements.tsv").open("w", encoding="utf-8") as f:
        f.write("element\tplan\tpull\tlog\tline\n")
        for element in ordered:
            outcome, log, line = rows[element]
            f.write("\t".join((clean(element), plan.get(element, "not in plan"), outcome, clean(log), clean(line))) + "\n")
    print(f"artifact_name=compare-run-{verdict}")
    print(f"notice={notice}")


if __name__ == "__main__":
    main()
