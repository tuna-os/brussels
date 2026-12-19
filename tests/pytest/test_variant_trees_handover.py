"""Hand-over of variant layer trees from build_final to publish (#352).

`build_final` builds the variant layer trees and `publish` downloads them.
On "Re-run failed jobs", `build_final` is not re-run and `github.run_attempt`
increments, so `publish` cannot re-derive the artifact name from
`github.run_attempt`. `build_final` must export the artifact name as a job
output, `publish` must download by that output, and the retention must cover
more than one day for delayed reruns.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "build-multirunner.yml"


def _job_block(text: str, name: str) -> str:
    match = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  [A-Za-z0-9_]+:|\Z)", text, re.M | re.S)
    assert match, f"job {name!r} not found in {WORKFLOW.name}"
    return match.group(1)


def _step_block(job_text: str, step_name: str) -> str:
    match = re.search(
        rf"^      - name: {re.escape(step_name)}\n(.*?)(?=^      - (?:name|uses):|\Z)",
        job_text,
        re.M | re.S,
    )
    assert match, f"step {step_name!r} not found"
    return match.group(1)


def test_variant_trees_artifact_name_passes_via_job_output():
    text = WORKFLOW.read_text()
    build_final = _job_block(text, "build_final")
    publish = _job_block(text, "publish")

    download = _step_block(publish, "Download the variant layer trees")
    assert "github.run_attempt" not in download, (
        "publish must not use github.run_attempt to locate the variant-trees artifact"
    )
    dl_name = re.search(
        r"^\s+name:\s*\$\{\{\s*needs\.build_final\.outputs\.([A-Za-z0-9_]+)\s*\}\}\s*$",
        download,
        re.M,
    )
    assert dl_name, "Download the variant layer trees must read needs.build_final.outputs.<name>"
    output_key = dl_name.group(1)

    outputs_match = re.search(r"^    outputs:\n((?:      .*\n)+)", build_final, re.M)
    assert outputs_match, "build_final must define outputs"
    out_expr = re.search(
        rf"^\s+{re.escape(output_key)}:\s*\$\{{\{{\s*(steps\.[A-Za-z0-9_]+\.outputs\.[A-Za-z0-9_]+)\s*\}}\}}\s*$",
        outputs_match.group(1),
        re.M,
    )
    assert out_expr, f"build_final.outputs.{output_key} must export a step output"
    step_ref = out_expr.group(1)
    _, step_id, _, out_key = step_ref.split(".")

    producer = re.search(
        rf"^      - name: .*\n        id: {re.escape(step_id)}\n(.*?)(?=^      - (?:name|uses):|\Z)",
        build_final,
        re.M | re.S,
    )
    assert producer, f"step with id {step_id!r} not found in build_final"
    assert f"{out_key}=" in producer.group(1), (
        f"step {step_id!r} must write {out_key}= to GITHUB_OUTPUT"
    )

    upload = _step_block(build_final, "Upload the variant layer trees")
    up_name = re.search(rf"^\s+name:\s*\$\{{\{{\s*{re.escape(step_ref)}\s*\}}\}}\s*$", upload, re.M)
    assert up_name, f"Upload the variant layer trees must upload using {step_ref}"


def test_variant_trees_artifact_retention_exceeds_one_day():
    text = WORKFLOW.read_text()
    build_final = _job_block(text, "build_final")
    upload = _step_block(build_final, "Upload the variant layer trees")
    retention = re.search(r"^\s+retention-days:\s*(\d+)\s*$", upload, re.M)
    assert retention, "Upload the variant layer trees must set retention-days"
    assert int(retention.group(1)) >= 3, (
        f"retention-days={retention.group(1)} is too short for delayed reruns"
    )


def test_non_publishing_runs_still_build_and_lint_variants():
    """A branch dispatch or push_image=false run skips publish, so build_final
    must build and lint the variant images itself on those runs."""
    text = WORKFLOW.read_text()
    build_final = _job_block(text, "build_final")
    step = _step_block(build_final, "Build + lint variant images (no publish)")
    cond = re.search(r"^        if: (.*)$", step, re.M)
    assert cond and "!(" in cond.group(1), "must run only when nothing is published"
    assert "just export-variant" in step
    assert "just lint" in step


def test_staging_images_are_deleted_after_publish():
    text = WORKFLOW.read_text()
    job = _job_block(text, "cleanup_staging")
    assert "needs: [build_final, secure_boot_sign, publish]" in job
    assert "if: ${{ always()" in job
    assert "packages: write" in job
    assert "environment" not in job
    assert "actions/checkout" not in job
    assert "unsigned-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}" in job
    assert "signed-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}" in job
