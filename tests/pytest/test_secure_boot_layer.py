"""Contract tests for the Secure Boot layer of the publish job (#315).

The signature is not part of the BuildStream build. The publish path of
build-final.yml adds it as one layer with the tunaOS installer-medium/
secure-boot tooling, at a pinned commit, and then checks it with sbverify
and no key. These tests keep that wiring honest:

- only the publish condition (main or stable, not a dispatch without
  push_image) reaches the key;
- the key is in the environment of exactly one step;
- the layer goes on before the push, so cosign and promotion name the
  digest that has it;
- the key-free check follows the signing step;
- the 7-stage installer workflow is called from tuna-os/tunaOS, not copied,
  and does not publish by default.
"""

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
CALLEE = WORKFLOWS / "build-multirunner.yml"
INSTALLER = WORKFLOWS / "image-installer.yml"
SECRETS = ("TUNAOS_SB_KEY", "TUNAOS_SB_CERT")
PUBLISH = (
    "(github.ref == 'refs/heads/main' || github.ref == 'refs/heads/stable')"
    " && (github.event_name != 'workflow_dispatch' || inputs.push_image)"
)
SNAKEOIL = "tests/fixtures/secure-boot/gnome-build-meta-snakeoil-vendor.crt"
SHA = re.compile(r"[0-9a-f]{40}")


def _jobs():
    return yaml.safe_load(CALLEE.read_text())["jobs"]


def _steps(job="publish"):
    return _jobs()[job]["steps"]


def _index(steps, name):
    return next(i for i, step in enumerate(steps) if step.get("name") == name)


def test_only_one_step_gets_the_key_and_only_in_the_signing_job():
    # Since #352 the key is in a job of its own (secure_boot_sign). It runs
    # no code of this repository; build_final and publish never see it.
    for job in ("build_final", "publish"):
        assert not any(name in str(_jobs()[job]) for name in SECRETS), job
        assert "environment" not in _jobs()[job], job
    steps = _steps("secure_boot_sign")
    holders = [step for step in steps if any(f"secrets.{name}" in str(step.get("env", {})) for name in SECRETS)]
    assert [step["name"] for step in holders] == ["Add the Secure Boot layer"]
    assert PUBLISH in steps[_index(steps, "Checkout the Secure Boot tooling")]["if"]
    # No other workflow file reads the secrets.
    for path in WORKFLOWS.glob("*.y*ml"):
        if path.name != CALLEE.name:
            assert not any(f"secrets.{name}" in path.read_text() for name in SECRETS), path.name


def test_the_layer_goes_on_after_the_export_and_before_the_push():
    jobs = _jobs()
    assert jobs["secure_boot_sign"]["needs"] == "build_final"
    assert set(jobs["publish"]["needs"]) == {"build_final", "secure_boot_sign", "boot_gate"}
    assert jobs["sign_final"]["needs"] == "publish"
    build = _steps("build_final")
    assert _index(build, "Export OCI image") < _index(build, "Stage the unsigned image")
    sign_steps = _steps("secure_boot_sign")
    assert [step.get("name") for step in sign_steps] == [
        "Checkout the Secure Boot tooling",
        "Pull the unsigned image",
        "Add the Secure Boot layer",
        "Push the signed image",
    ]
    publish = _steps()
    order = [
        _index(publish, name)
        for name in (
            "Pull the signed image",
            "Checkout the Secure Boot tooling",
            "Verify the Secure Boot layer",
            "Build + lint variant images",
            "Verify the Secure Boot layer of the variant images",
            "Login to GHCR (podman)",
            "Push to GHCR",
        )
    ]
    assert order == sorted(order)
    sign_step = sign_steps[_index(sign_steps, "Add the Secure Boot layer")]
    sign = sign_step["run"]
    verify = publish[_index(publish, "Verify the Secure Boot layer")]
    assert "image/sign-image.sh" in sign and "localhost/secure-boot-signing:latest" in sign
    # A missing key must stop the publish; nothing may swallow the failure.
    assert "||" not in sign and "continue-on-error" not in str(sign_step)
    assert "image/verify-image.sh" in verify["run"]
    assert "TUNAOS_SB" not in str(verify.get("env", {})) and "||" not in verify["run"]
    # The public test signature of gnome-build-meta must not ship, in the
    # base image or in a variant.
    variants = publish[_index(publish, "Verify the Secure Boot layer of the variant images")]
    assert PUBLISH in variants["if"]
    for step in (verify, variants):
        assert f"--reject-cert {SNAKEOIL}" in step["run"]
    assert (REPO / SNAKEOIL).read_text().startswith("-----BEGIN CERTIFICATE-----")
    assert not list((REPO / "tests/fixtures/secure-boot").glob("*.key"))


def test_the_tooling_checkout_is_pinned_and_keeps_no_credentials():
    for job in ("secure_boot_sign", "publish"):
        steps = _steps(job)
        checkout = steps[_index(steps, "Checkout the Secure Boot tooling")]["with"]
        assert checkout["repository"] == "tuna-os/tunaOS"
        assert SHA.fullmatch(checkout["ref"])
        assert checkout["persist-credentials"] is False
        # secureboot.py loads scripts/lib/tunaos_config.py from the same checkout.
        assert checkout["sparse-checkout"].split() == [
            "installer-medium/secure-boot",
            "scripts/lib",
        ]
    # One pin for both jobs.
    refs = {_steps(j)[_index(_steps(j), "Checkout the Secure Boot tooling")]["with"]["ref"] for j in ("secure_boot_sign", "publish")}
    assert len(refs) == 1


def test_the_build_job_has_no_token_that_can_sign_a_release():
    # sign_final holds the OIDC grant of cosign; this job must not gain one.
    for name in ("build_final", "secure_boot_sign", "publish"):
        assert "id-token" not in _jobs()[name]["permissions"], name


def test_installer_workflow_calls_tunaos_at_one_pinned_commit_and_does_not_publish_by_default():
    workflow = yaml.safe_load(INSTALLER.read_text())
    triggers = workflow[True]  # PyYAML reads the key `on` as True
    assert set(triggers) == {"workflow_dispatch"}
    assert triggers["workflow_dispatch"]["inputs"]["publish"]["default"] is False
    assert workflow["permissions"] == {}
    # The called workflow uses the group image-installer-<ref>. The same
    # group here is a deadlock, and the run fails at start.
    assert workflow["concurrency"]["group"].startswith("image-installer-caller-")
    job = workflow["jobs"]["e2e"]
    repo, _, ref = job["uses"].partition("@")
    assert repo == "tuna-os/tunaOS/.github/workflows/image-installer.yml"
    assert SHA.fullmatch(ref) and job["with"]["tunaos_ref"] == ref
    assert job["with"]["cell"] == "brussels:xfce"
    assert job["with"]["dest"] == "ghcr.io/tuna-os/brussels-installer"
    assert "secrets" not in job


def test_the_document_states_the_limits():
    text = (REPO / "docs" / "secure-boot.md").read_text()
    for needle in (
        "initramfs",
        "command line",
        "MokManager",
        "TUNAOS_SB_KEY",
        "throwaway",
        "shim-x64-16.1-7",
    ):
        assert needle in text, needle


def test_the_fallback_workflow_cannot_publish_the_test_signed_loader():
    fallback = yaml.safe_load((WORKFLOWS / "build-and-publish-xfce-linux.yml").read_text())
    steps = next(iter(fallback["jobs"].values()))["steps"]
    names = [step.get("name") for step in steps]
    guard = steps[names.index("Refuse to publish the test-signed loader")]
    push = steps[names.index("Push to GHCR")]
    assert names.index("Refuse to publish the test-signed loader") < names.index("Push to GHCR")
    assert guard["if"] == push["if"]
    assert f"sbverify --cert {SNAKEOIL}" in guard["run"] and "exit 1" in guard["run"]
    assert "secrets." not in str(guard)
