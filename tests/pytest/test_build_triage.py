"""Exercise the build triage workflow against a mocked GitHub CLI."""

import json
import os
import stat
import subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = REPO / ".github/workflows/build-triage.yml"


def _workflow():
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text())
    return workflow.get("on", workflow.get(True)), workflow


def _run_triage(tmp_path, input_run_id="", jobs=None):
    on, workflow = _workflow()
    steps = workflow["jobs"]["triage"]["steps"]
    target_step, report_step = steps
    latest_run_id = "845"
    if jobs is None:
        jobs = [
            {
                "id": 101,
                "name": "build_final",
                "conclusion": "failure",
                "steps": [
                    {"name": "Prepare build", "conclusion": "success"},
                    {"name": "Build final image", "conclusion": "failure"},
                ],
            },
            {
                "id": 102,
                "name": "multirunner",
                "conclusion": "success",
                "steps": [{"name": "Build chunks", "conclusion": "success"}],
            },
        ]

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls_file = tmp_path / "gh-calls.jsonl"
    fake_gh = bin_dir / "gh"
    fake_gh.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "args = sys.argv[1:]\n"
        "with open(os.environ['GH_CALLS'], 'a') as calls:\n"
        "    calls.write(json.dumps(args) + '\\n')\n"
        "if args[0] == 'api':\n"
        "    endpoint = next(arg for arg in args if arg.startswith('repos/'))\n"
        "    if '/actions/workflows/' in endpoint:\n"
        "        print(os.environ['LATEST_RUN_ID'])\n"
        "    else:\n"
        "        for job in json.load(open(os.environ['JOBS_JSON']))['jobs']:\n"
        "            print(json.dumps(job))\n"
        "elif args[0:2] == ['run', 'view']:\n"
        "    job_id = args[args.index('--job') + 1]\n"
        "    for line in range(1, 176):\n"
        "        print(f'job-{job_id} log line {line}')\n"
    )
    fake_gh.chmod(fake_gh.stat().st_mode | stat.S_IEXEC)

    jobs_file = tmp_path / "jobs.json"
    jobs_file.write_text(json.dumps({"jobs": jobs}))
    output_file = tmp_path / "github-output"
    summary_file = tmp_path / "step-summary"
    environment = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "GH_TOKEN": "mock-token",
        "GH_REPO": "tuna-os/brussels",
        "INPUT_RUN_ID": input_run_id,
        "LATEST_RUN_ID": latest_run_id,
        "JOBS_JSON": str(jobs_file),
        "GH_CALLS": str(calls_file),
        "GITHUB_OUTPUT": str(output_file),
        "GITHUB_STEP_SUMMARY": str(summary_file),
    }

    target = subprocess.run(
        ["bash", "-c", target_step["run"]],
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    resolved_run_id = output_file.read_text().strip().split("=", 1)[1]
    report_env = {**environment, "RUN_ID": resolved_run_id}
    report = subprocess.run(
        ["bash", "-c", report_step["run"]],
        env=report_env,
        check=True,
        capture_output=True,
        text=True,
    )
    calls = [json.loads(line) for line in calls_file.read_text().splitlines()]
    summary = summary_file.read_text()
    return on, workflow, target.stdout + report.stdout, calls, summary


def test_dispatch_selects_latest_completed_main_run_and_reports_failures(tmp_path):
    on, workflow, output, calls, summary = _run_triage(tmp_path)

    assert set(on) == {"workflow_dispatch"}
    assert on["workflow_dispatch"]["inputs"]["run_id"]["default"] == ""
    assert workflow["permissions"] == {"actions": "read"}
    assert len(workflow["jobs"]) == 1
    assert workflow["jobs"]["triage"]["runs-on"] == "ubuntu-26.04"
    assert "repos/tuna-os/brussels/actions/workflows/build-multirunner.yml/runs?branch=main&status=completed&per_page=1" in " ".join(calls[0])
    assert any(
        "repos/tuna-os/brussels/actions/runs/845/jobs?per_page=100" in " ".join(call)
        for call in calls
    )
    assert "845" in summary
    assert "build_final — failure" in output
    assert "- `Build final image` — `failure`" in output
    assert "multirunner — success" in output
    assert "job-101 log line 25" not in output
    assert "job-101 log line 26" in output
    assert "job-101 log line 175" in output
    assert any(
        call[:3] == ["run", "view", "845"] and "--job" in call and "--log-failed" in call
        for call in calls
    )
    assert "- `Build final image` — `failure`" in summary
    assert "multirunner" in summary
    assert "job-101 log line" not in summary


def test_dispatch_can_report_an_explicit_run_id_without_selecting_latest(tmp_path):
    _, _, output, calls, summary = _run_triage(tmp_path, input_run_id="90210")

    assert "90210" in summary
    assert not any("/actions/workflows/" in " ".join(call) for call in calls)
    assert any(
        call[:3] == ["run", "view", "90210"] and "--log-failed" in call
        for call in calls
    )


def test_dispatch_triages_timed_out_jobs_and_steps(tmp_path):
    jobs = [
        {
            "id": 103,
            "name": "build_final",
            "conclusion": "timed_out",
            "steps": [{"name": "Build final image", "conclusion": "timed_out"}],
        },
    ]

    _, _, output, calls, summary = _run_triage(tmp_path, jobs=jobs)

    assert "build_final — timed_out" in output
    assert "- `Build final image` — `timed_out`" in output
    assert "job-103 log line 26" in output
    assert any(
        call[:3] == ["run", "view", "845"]
        and "--job" in call
        and call[call.index("--job") + 1] == "103"
        and "--log-failed" in call
        for call in calls
    )
    assert "build_final" in summary
    assert "- `Build final image` — `timed_out`" in summary
