"""Invariants across the live-ISO build scripts.

Each assertion here encodes a bug class that actually shipped (see
docs/ci-and-iso-pipeline.md troubleshooting table). Cheap to run, no
containers needed — pure source inspection.
"""

import importlib.util
import os
import re
import runpy
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TARGET = "xfce-linux"
INSTALLER_APP = "org.tunaos.InstallerXfce"
READY_MARKER = "XFCE_LINUX_LIVE_READY"

SRC = REPO / TARGET / "src"
INSTALL_FLATPAKS = (SRC / "install-flatpaks.sh").read_text()
CONFIGURE_LIVE = (SRC / "configure-live.sh").read_text()
CONTAINERFILE = (REPO / TARGET / "Containerfile").read_text()


def test_installer_app_id_consistent():
    """install-flatpaks.sh and configure-live.sh must bake and wire the SAME
    installer app ID — they once drifted apart and the installer never
    launched (autostart + fisherman symlink pointed at an uninstalled app)."""
    assert INSTALLER_APP in INSTALL_FLATPAKS
    assert INSTALLER_APP in CONFIGURE_LIVE
    for stale in ("org.bootcinstaller.Installer", "org.xfceinstaller"):
        assert stale not in INSTALL_FLATPAKS, f"stale installer id {stale} in install-flatpaks.sh"
        assert stale not in CONFIGURE_LIVE.replace(
            # the polkit action id is shared and fine
            "org.tunaos.Installer.install", ""
        ), f"stale installer id {stale} in configure-live.sh"


def test_live_ready_marker_present():
    """CI's boot gate greps the serial log for the ready marker; if
    configure-live.sh stops printing it every ISO 'fails' to boot."""
    assert READY_MARKER in CONFIGURE_LIVE


def test_payload_ref_points_at_our_image():
    ref = (REPO / TARGET / "payload_ref").read_text().strip()
    assert ref.startswith("ghcr.io/tuna-os/brussels:"), ref


def test_polkit_action_id_is_shared_constant():
    """All four frontends escalate via the shared action id; renaming it
    breaks every installer at once."""
    assert "org.tunaos.Installer.install" in CONFIGURE_LIVE


def test_fisherman_var_tmp_redirect_is_contained():
    """The shipped installer Flatpak's fisherman predates tuna-os/fisherman#530.

    It bind-mounts the target scratch over the host /var/tmp for the whole
    install; a PrivateTmp service that starts in that window pins the target
    and finalize fails with EBUSY (fisherman#505). The E2E install library runs the
    binary in a private mount namespace so the bind is invisible to every
    other process and disappears with it, like #530 does inside fisherman.
    """
    lib = (REPO / "scripts/lib-install-qemu.sh").read_text()
    assert "unshare --mount --propagation private" in lib
    # Both the composefs and bootcDirect paths must go through the helper.
    assert 'lib_fisherman_cmd /usr/local/bin/fisherman' in lib
    assert lib.count('lib_fisherman_cmd /usr/local/bin/fisherman') >= 2
    # An unavailable unshare must fall back to the old host-wide bind, not
    # silently drop the containment while claiming it.
    assert "no private mount namespace" in lib


def test_fisherman_symlink_target():
    """Frontends run `pkexec /usr/local/bin/fisherman`; the symlink must be
    created and the polkit annotate path must match."""
    assert "/usr/local/bin/fisherman" in CONFIGURE_LIVE
    assert re.search(r"annotate.*exec\.path.*>/usr/local/bin/fisherman<", CONFIGURE_LIVE)


def test_containerfile_wires_this_targets_dracut_module():
    assert f"95{TARGET}-isofile" in CONTAINERFILE
    module_dir = REPO / TARGET / "src" / "dracut" / f"95{TARGET}-isofile"
    assert (module_dir / "module-setup.sh").exists()
    setup = (module_dir / "module-setup.sh").read_text()
    hook = re.search(r'inst_hook initqueue \d+ "\$moddir/([^"]+)"', setup)
    assert hook, "module-setup.sh must install an initqueue hook"
    assert (module_dir / hook.group(1)).exists(), f"hook script {hook.group(1)} missing"


def test_single_root_justfile():
    """just >=1.30 hard-errors when both justfile and Justfile exist — this
    killed every CI invocation once. Extra recipes belong in iso.justfile."""
    assert (REPO / "Justfile").exists()
    assert not (REPO / "justfile").exists(), "second root justfile reintroduced"
    assert 'import "iso.justfile"' in (REPO / "Justfile").read_text()


def test_justfile_directory_paths_resolve():
    """The dashboard moved to tools/ and `just dashboard` kept launching the
    old root path, failing silently in a backgrounded process. Every
    {{justfile_directory()}}/<path> literal must exist in the repository."""
    # Build outputs a recipe writes itself.
    generated = {"files/fakecap/fakecap-restore"}
    sources = [REPO / "Justfile", REPO / "iso.justfile", *sorted((REPO / "just").glob("*.just"))]
    pattern = re.compile(r'\{\{justfile_directory\(\)\}\}/([^\s"\'`)]+)')
    missing = []
    for src in sources:
        for m in pattern.finditer(src.read_text()):
            rel = m.group(1)
            if rel not in generated and not (REPO / rel).exists():
                missing.append(f"{src.name}: {rel}")
    assert not missing, f"Justfile paths that do not exist: {missing}"


def test_no_tracked_elf_binaries():
    """The publish job once ran a prebuilt binary from git as root (#307)."""
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=REPO)
    binaries = []
    for entry in filter(None, tracked.split(b"\0")):
        path = REPO / os.fsdecode(entry)
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            if stream.read(4) == b"\x7fELF":
                binaries.append(os.fsdecode(entry))
    assert not binaries, f"tracked ELF binaries: {binaries}"


def test_dashboard_defaults_target_this_project():
    src = (REPO / "tools" / "bst-dashboard.py").read_text()
    assert "oci/aurora.bst" not in src
    assert "oci/xfce-linux.bst" in src
    assert (REPO / "elements" / "oci" / "xfce-linux.bst").exists()
    assert "dirname(os.path.dirname(os.path.abspath(__file__)))" in src


def test_gitignore_does_not_swallow_target_containerfile():
    """An unanchored 'Containerfile' rule once silently dropped
    <target>/Containerfile from the repo."""
    gitignore = (REPO / ".gitignore").read_text() if (REPO / ".gitignore").exists() else ""
    for line in gitignore.splitlines():
        line = line.strip()
        assert line != "Containerfile", (
            "unanchored Containerfile gitignore rule — use /Containerfile"
        )


def test_no_quiet_karg_in_elements():
    """CI serial-log assertions depend on boot messages; a kargs.d drop-in
    adding 'quiet' would blind every boot gate."""
    for bst in (REPO / "elements").rglob("*.bst"):
        text = bst.read_text()
        if "kargs.d" in text:
            assert '"quiet"' not in text, f"{bst} adds quiet karg"


def test_automatic_checks_and_iso_builds_preserve_every_run():
    """Shared groups evict pending runs even with cancel-in-progress false.

    Preserve automatic triggers with run IDs; only PR updates and manual ISO
    reruns may supersede work. Lint is part of the Test workflow.
    """
    workflows = REPO / ".github" / "workflows"
    cases = {
        "test.yml": (
            "${{ github.workflow }}-${{ github.event.pull_request.number || github.run_id }}",
            "${{ github.event_name == 'pull_request' }}",
        ),
        "build-iso.yml": (
            "${{ github.workflow }}-${{ github.event_name }}-"
            "${{ github.event_name == 'workflow_dispatch' && github.ref_name || github.run_id }}",
            "${{ github.event_name == 'workflow_dispatch' }}",
        ),
    }
    for name, (group, cancel) in cases.items():
        text = (workflows / name).read_text()
        assert f"  group: {group}\n" in text, name
        assert f"  cancel-in-progress: {cancel}\n" in text, name


def test_image_publish_cancels_superseded_runs():
    text = (REPO / ".github/workflows/build-and-publish-xfce-linux.yml").read_text()
    assert "concurrency:" in text
    assert re.search(r"^  cancel-in-progress: true$", text, re.MULTILINE)


def test_scheduled_multirunner_preserves_in_progress_builds():
    """The multi-hour scheduled build must queue instead of discarding work."""
    workflow = (REPO / ".github" / "workflows" / "build-multirunner.yml").read_text()

    assert not re.search(r"^\s*push:\s*(?:#.*)?$", workflow, re.MULTILINE)
    assert re.search(
        r"^\s*cancel-in-progress:\s*false\s*(?:#.*)?$", workflow, re.MULTILINE
    )


def test_chained_iso_requires_successful_same_repo_image_build():
    """Failed/cancelled image builds must not launch an ISO against stale tags.

    A fork PR branch named main must not reach the job's secrets either: only
    same-repo schedule or workflow_dispatch runs of the image build count.
    """
    workflow = (REPO / ".github/workflows/build-iso.yml").read_text()
    job = workflow.split("  build-and-publish:\n", 1)[1].split("    steps:", 1)[0]
    guard = re.search(r"    if: >-\n((?:      .*\n)+)", job)
    assert guard, "guard the job before allocating a runner"
    assert " ".join(guard.group(1).split()) == (
        "github.event_name != 'workflow_run' || "
        "(github.event.workflow_run.conclusion == 'success' && "
        "github.event.workflow_run.head_repository.full_name == github.repository && "
        "contains(fromJSON('[\"schedule\", \"workflow_dispatch\"]'), "
        "github.event.workflow_run.event))"
    )


def test_iso_verify_instructions_pin_the_signing_branch():
    """The documented identity must name a branch, not only the workflow file.

    A keyless certificate carries the ref the workflow ran from. A pattern
    that ends at "build-iso.yml@" also accepts a signature made on any other
    branch, where branch protection does not apply.
    """
    readme = (REPO / "README.md").read_text()
    patterns = re.findall(r"--certificate-identity-regexp '([^']+)'", readme)
    assert patterns, "README.md documents the ISO verify command"
    main = "https://github.com/tuna-os/brussels/.github/workflows/build-iso.yml@refs/heads/main"
    for pattern in patterns:
        assert re.search(pattern, main), pattern
        for ref in ("refs/heads/feature", "refs/heads/main-2", "refs/tags/v1", "refs/pull/1/merge"):
            other = main.rsplit("@", 1)[0] + "@" + ref
            assert not re.search(pattern, other), f"{pattern} accepts {ref}"


def test_qemu_ssh_forwards_bind_loopback():
    """An empty hostfwd address listens on every interface. A debug ISO has
    published passwords and root login, and every caller connects to
    127.0.0.1 anyway."""
    recipes = "".join(
        path.read_text()
        for path in [REPO / "iso.justfile", *sorted((REPO / "just").glob("*.just"))]
    )
    forwards = re.findall(r"hostfwd=tcp:([^:]*):", recipes)
    assert len(forwards) >= 3
    assert set(forwards) == {"127.0.0.1"}, forwards


def test_qemu_serial_readers_use_qemu_privileges():
    """Root QEMU can create 0600 logs; unprivileged grep silently times out."""
    recipes = (REPO / "iso.justfile").read_text()
    # plain-wait-boot reads its log once per poll through "$SERIAL" and then
    # matches the copy in memory, so that read is the one to check.
    readers = [
        line.strip() for line in recipes.splitlines()
        if re.search(r"\b(?:grep|tail|cat)\b", line)
        and re.search(r"\{\{(?:luks|plain)-qemu-serial-|\"\$SERIAL\"", line)
    ]
    assert len(readers) >= 3
    for line in readers:
        assert re.search(r"sudo (?:grep|tail|cat)\b", line), line


def test_iso_signing_preserves_detached_outputs_with_cosign3():
    """Cosign 3's bundle defaults ignore the detached output paths."""
    workflow = (REPO / ".github/workflows/build-iso.yml").read_text()
    signing = workflow.split("cosign sign-blob", 1)[1].split("- name:", 1)[0]
    assert "--use-signing-config=false" in signing
    assert "--new-bundle-format=false" in signing
    for suffix in ("sig", "cert"):
        assert f'test -s "${{ISO}}.{suffix}"' in signing
    assert '--output-signature "${ISO}.sig"' in signing
    assert '--output-certificate "${ISO}.cert"' in signing
    # Fail closed before upload: verify with the consumer's detached inputs.
    verify = signing.split("cosign verify-blob", 1)[1]
    assert '--certificate "${ISO}.cert"' in verify
    assert '--signature "${ISO}.sig"' in verify
    assert "--certificate-oidc-issuer https://token.actions.githubusercontent.com" in verify
    assert signing.index("cosign verify-blob") < signing.index("sig_path=")


def test_session_smoke_marker_and_gate():
    """live-ready only proves the display manager started. The session smoke marker proves
    the autologin xfwl4 session came up, and build-iso.yml must gate on it
    (not on the FAILED token, which only carries diagnostics)."""
    assert "XFCE_LINUX_SESSION_READY" in CONFIGURE_LIVE
    assert "systemctl enable session-ready.service" in CONFIGURE_LIVE
    for proc in ("xfwl4", "xfce4-session", "xfce4-panel", "xfdesktop"):
        assert proc in CONFIGURE_LIVE
    workflow = (REPO / ".github" / "workflows" / "build-iso.yml").read_text()
    assert "scripts/live-boot-check.sh" in workflow
    check = (REPO / "scripts" / "live-boot-check.sh").read_text()
    assert 'grep -aq "XFCE_LINUX_SESSION_READY" "$SERIAL" || fail' in check


def test_iso_boot_check_gives_xfwl4_a_render_node():
    """xfwl4 refuses a GPU without a render node, so a VM without virgl always
    ends at the GDM greeter, however good the ISO is (#350)."""
    workflow = (REPO / ".github" / "workflows" / "build-iso.yml").read_text()
    check = (REPO / "scripts" / "live-boot-check.sh").read_text()
    assert "xvfb-run -a -s '-screen 0 3840x2160x24'" in workflow
    assert "qemu-system-gui" in workflow
    assert "-vga none -device virtio-vga-gl" in check
    assert "-display sdl,gl=on" in check
    assert "LIBGL_ALWAYS_SOFTWARE=1" in check


def test_live_markers_do_not_open_the_serial_port():
    """serial-getty@ttyS0 hangs up /dev/ttyS0 when it starts. A marker unit
    that holds that tty loses its output, also the FAILED diagnostics (#350)."""
    assert "TTYPath=" not in CONFIGURE_LIVE
    for unit in ("live-ready.service", "session-ready.service"):
        body = CONFIGURE_LIVE.split(f"/usr/lib/systemd/system/{unit} <<", 1)[1].split("[Install]", 1)[0]
        assert "StandardOutput=journal+console" in body, unit


def test_screenshot_capture_enables_virgl():
    """The screenshot VM uses virgl while the host renders with llvmpipe."""
    workflow = (REPO / ".github" / "workflows" / "capture-screenshots.yml").read_text()
    capture = workflow.split("- name: Capture screenshots\n", 1)[1].split(
        "- name:", 1
    )[0]
    script = (REPO / "scripts" / "capture-screenshots.py").read_text()

    assert "--gl" in capture
    for package in ("libegl-mesa0", "libgl1-mesa-dri", "libgbm1"):
        assert package in workflow
    assert "qemu-system-gui" in workflow
    assert "x11-utils" in workflow, "--gl finds the QEMU window with xwininfo"
    assert "imagemagick" in workflow, "--gl reads the QEMU window with import"
    assert "xvfb" in workflow
    # SDL centers its first, smaller window and only resizes it afterwards, so
    # a 1920x1080 screen would cut off the guest picture.
    assert "xvfb-run -a -s '-screen 0 3840x2160x24'" in capture
    assert "modprobe vgem" not in workflow
    assert "renderD*" not in workflow
    assert "virtio-vga-gl,xres={WIDTH},yres={HEIGHT}" in script
    assert 'GL_DISPLAYS = ("sdl,gl=on", "sdl,gl=es")' in script
    assert 'parser.add_argument("--rendernode"' not in script
    assert 'parser.add_argument("--gl"' in script


def test_screenshot_capture_checks_egl_and_qemu_startup():
    """Catch missing host EGL loaders before the ISO build and report early
    QEMU exits instead of hiding them behind a missing QMP socket."""
    workflow = (REPO / ".github" / "workflows" / "capture-screenshots.yml").read_text()
    script = (REPO / "scripts" / "capture-screenshots.py").read_text()

    assert "libegl1" in workflow, "QEMU --gl needs libEGL.so.1"
    assert "libgles2" in workflow
    assert "libgl1" in workflow
    assert workflow.index("- name: Preflight host EGL") < workflow.index(
        "- name: Build debug ISO"
    )
    assert "libEGL.so.1" in workflow
    assert "libGLESv2.so.2" in workflow
    capture = workflow.split("- name: Capture screenshots\n", 1)[1].split(
        "- name:", 1
    )[0]
    assert 'GBM_ALWAYS_SOFTWARE: "1"' in capture
    assert 'LIBGL_ALWAYS_SOFTWARE: "1"' in capture
    assert "vm.poll()" in script
    assert "QEMU ended first" in script


def test_screenshot_capture_qemu_gpu_modes(tmp_path):
    """Keep the original display by default and select virgl only with --gl."""
    namespace = runpy.run_path(str(REPO / "scripts" / "capture-screenshots.py"))
    args = Namespace(
        qemu="qemu",
        memory="8G",
        cpus=2,
        ovmf_code=Path("/ovmf-code"),
        format="qcow2",
        disk=Path("/disk"),
        out=tmp_path,
        gl=False,
    )

    plain = namespace["qemu_command"](args, tmp_path, "none")
    assert plain[plain.index("-device") + 1] == "virtio-vga,xres=1920,yres=1080"
    assert plain[plain.index("-display") + 1] == "none"

    assert f"file:{tmp_path / 'serial.log'}" in plain

    args.gl = True
    for display in namespace["GL_DISPLAYS"]:
        gl = namespace["qemu_command"](args, tmp_path, display)
        assert gl[gl.index("-device") + 1] == "virtio-vga-gl,xres=1920,yres=1080"
        assert gl[gl.index("-display") + 1] == display
        # A core file of QEMU must not contain the RAM of the guest.
        assert "dump-guest-core=off" in gl[gl.index("-machine") + 1].split(",")


def test_screenshot_capture_retries_missing_surface(tmp_path, monkeypatch, capsys):
    """Missing QMP display surfaces should not abort remaining captures."""
    namespace = runpy.run_path(str(REPO / "scripts" / "capture-screenshots.py"))
    attempts = []

    class Qmp:
        def run(self, command, **arguments):
            attempts.append(command)
            raise RuntimeError("screendump: no surface")

    monkeypatch.setattr("time.sleep", lambda _: None)
    namespace["take_screenshot"](
        "desktop", Namespace(out=tmp_path, settle=0, gl=False), Qmp()
    )

    assert attempts == ["screendump"] * 3
    assert "NOT captured: desktop" in capsys.readouterr().out
    assert not (tmp_path / "desktop.png").exists()


def _fake_x11(monkeypatch, title):
    """Replace xwininfo and ImageMagick `import` for one window with title."""
    calls = []

    def run(command, **_kwargs):
        calls.append(command[0])
        if command[0] == "xwininfo":
            tree = f'     0x200007 "{title}": ("qemu" "qemu")  1920x1080+1600+840  +1600+840\n'
            return subprocess.CompletedProcess(command, 0, tree, "")
        assert command[command.index("-window") + 1] == "0x200007"
        Path(command[-1].removeprefix("png:")).write_bytes(b"png")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("subprocess.run", run)
    monkeypatch.setattr("time.sleep", lambda _: None)
    return calls


class _NoSurfaceQmp:
    """QEMU has no surface to dump while the guest scans out a GL texture."""

    def run(self, command, **_arguments):
        raise RuntimeError(f"{command}: no surface")


@pytest.mark.parametrize("suffix", ["", " - Press Ctrl-Alt-G to exit grab"])
def test_screenshot_capture_gl_reads_the_qemu_window(tmp_path, monkeypatch, capsys, suffix):
    """QMP screendump cannot read a virgl scanout, whatever the display is."""
    namespace = runpy.run_path(str(REPO / "scripts" / "capture-screenshots.py"))
    _fake_x11(monkeypatch, f"QEMU (brussels-screenshots-0){suffix}")

    namespace["take_screenshot"]("desktop", Namespace(out=tmp_path, settle=0, gl=True), _NoSurfaceQmp())

    assert (tmp_path / "desktop.png").read_bytes() == b"png"
    assert "NOT captured" not in capsys.readouterr().out


def test_screenshot_capture_gl_continues_without_a_window(tmp_path, monkeypatch, capsys):
    namespace = runpy.run_path(str(REPO / "scripts" / "capture-screenshots.py"))
    calls = _fake_x11(monkeypatch, "another window")

    namespace["take_screenshot"]("desktop", Namespace(out=tmp_path, settle=0, gl=True), _NoSurfaceQmp())

    assert calls == ["xwininfo"] * 3, "import without a window waits for a mouse click"
    assert "NOT captured: desktop" in capsys.readouterr().out


def test_screenshot_capture_failure_picture_keeps_the_first_error(tmp_path, monkeypatch, capsys):
    """An unavailable failure.png must not replace the error that stopped the run."""
    namespace = runpy.run_path(str(REPO / "scripts" / "capture-screenshots.py"))
    _fake_x11(monkeypatch, "another window")

    namespace["save_failure_picture"](Namespace(out=tmp_path, gl=True), _NoSurfaceQmp())

    assert "NOT captured: failure" in capsys.readouterr().out


# Stands in for QEMU: answers QMP and the debug shell. RULES maps a part of a
# shell command to what happens: "die", "hang-up" (closes the socket, but the
# process lives on) or "fail" (the command exits with 1).
FAKE_QEMU = """#!{python}
import os, re, resource, signal, socket, sys, threading, time
from pathlib import Path

RULES = {rules!r}
display = sys.argv[sys.argv.index("-display") + 1]
with open({launches!r}, "a") as log:
    log.write(display + "\\n")
print("fake qemu on", display, flush=True)
paths = [a[5:].split(",")[0] for a in sys.argv if a.startswith("unix:")]
serial = next(a[5:] for a in sys.argv if a.startswith("file:"))
Path(serial).write_text("serial of " + display + "\\n")


def listen(path):
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    server.listen()
    return server


def qmp(server):
    file = server.accept()[0].makefile("rwb", buffering=0)
    file.write(b'{{"QMP": {{}}}}\\n')
    while file.readline():
        file.write(b'{{"return": {{}}}}\\n')


shell_server, qmp_server = map(listen, paths)
threading.Thread(target=qmp, args=(qmp_server,), daemon=True).start()
shell = shell_server.accept()[0]
for line in shell.makefile("r"):
    action = next((RULES[key] for key in RULES if key in line), "")
    if action == "die":
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.kill(os.getpid(), signal.SIGSEGV)
    if action == "hang-up":
        shell.shutdown(socket.SHUT_RDWR)
        time.sleep(60)
    number = re.search(r'"END""(\\d+)END', line)[1]
    code = 1 if action == "fail" else 0
    shell.sendall(f"output of {{line.split(';')[0]}}\\r\\nEND{{number}}END:{{code}}\\r\\n".encode())
"""


@pytest.fixture
def run_capture(tmp_path, monkeypatch):
    """Run main() of the capture script against FAKE_QEMU with rules."""
    spec = importlib.util.spec_from_file_location("capture_screenshots", REPO / "scripts" / "capture-screenshots.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "EXIT_WAIT", 1, raising=False)
    out, launches, qemu = tmp_path / "out", tmp_path / "launches", tmp_path / "qemu"
    (tmp_path / "vars.fd").write_bytes(b"")

    def run(rules, *options):
        qemu.write_text(FAKE_QEMU.format(python=sys.executable, rules=rules, launches=str(launches)))
        qemu.chmod(0o755)
        monkeypatch.setattr(sys, "argv", [
            "capture-screenshots.py", "disk", str(out), "--qemu", str(qemu),
            "--ovmf-code", "code.fd", "--ovmf-vars", str(tmp_path / "vars.fd"), *options,
        ])  # fmt: skip
        with pytest.raises(Exception) as error:
            module.main()
        return str(error.value), launches.read_text().splitlines(), out

    return run


def test_screenshot_capture_reports_qemu_death_by_signal(run_capture, capsys):
    """Run 50917238032 said only "the serial socket closed" (#425)."""
    message, launches, out = run_capture({"hostname brussels": "die"})

    assert "SIGSEGV" in message
    assert "display none" in message
    assert "hostname brussels" in message, "names the last shell command"
    assert launches == ["none"], "one attempt without --gl"
    assert "fake qemu on none" in (out / "qemu-none.log").read_text()
    stdout = capsys.readouterr().out
    assert "fake qemu on none" in stdout and "serial of none" in stdout


def test_screenshot_capture_says_when_qemu_is_still_running(run_capture):
    message, launches, _ = run_capture({"hostname brussels": "hang-up"}, "--gl")

    assert "still running" in message
    assert launches == ["sdl,gl=on"], "a live QEMU is no reason for the fallback"


def test_screenshot_capture_falls_back_to_gles_once(run_capture):
    message, launches, out = run_capture({"hostname brussels": "die"}, "--gl")

    assert launches == ["sdl,gl=on", "sdl,gl=es"]
    assert message.count("SIGSEGV") == 2
    for display in launches:
        assert f"display {display}" in message
        mode = display.replace(",", "-").replace("=", "-")
        assert f"fake qemu on {display}" in (out / f"qemu-{mode}.log").read_text()
        assert f"serial of {display}" in (out / f"serial-{mode}.log").read_text()
        assert (out / f"shell-{mode}.log").stat().st_size
        assert f"display {display}" in (out / "facts.txt").read_text()


def test_screenshot_capture_does_not_retry_a_guest_error(run_capture, capsys):
    message, launches, _ = run_capture({"hostname brussels": "fail"}, "--gl")

    assert "exit 1 from: hostname brussels" in message
    assert launches == ["sdl,gl=on"]
    assert "NOT captured: failure" in capsys.readouterr().out


def test_screenshot_capture_saves_facts_before_the_desktop(run_capture, capsys):
    """The facts that need no graphics survive a desktop that never starts."""
    message, _, out = run_capture({"command -v thunar": "fail", "graphical.target": "fail"}, "--gl")

    assert "graphical.target" in message
    facts = (out / "facts.txt").read_text()
    for part in ("/usr/lib/os-release", "uname -r", "xfwl4 --version", "command -v xfce4-terminal"):
        assert f"output of {part}" in facts or part in facts, part
    assert "FAILED: exit 1" in facts, "a failed command is recorded, not fatal"
    assert facts in capsys.readouterr().out


def test_screenshot_workflow_keeps_a_qemu_backtrace():
    workflow = (REPO / ".github" / "workflows" / "capture-screenshots.yml").read_text()
    capture = workflow.split("- name: Capture screenshots\n", 1)[1].split("- name:", 1)[0]
    assert re.search(r"^ +gdb\b|\bgdb -qq", workflow, re.MULTILINE), "gdb is installed"
    assert "ulimit -c unlimited" in capture
    core_dir = re.search(r"kernel\.core_pattern=(\S+)/core", workflow)[1]
    assert core_dir.startswith("/") and "shots" not in core_dir, "core files are not uploaded"

    report = workflow.split("- name: Report how QEMU ended\n", 1)[1].split("- name:", 1)[0]
    assert "if: failure()" in report
    for part in (core_dir, "thread apply all bt", "shots/qemu-backtrace.txt", "head -n 150",
                 "sudo dmesg | tail -n 50", "free -m"):
        assert part in report, part
    order = [workflow.index(f"- name: {name}\n") for name in
             ("Capture screenshots", "Report how QEMU ended", "Upload screenshots")]
    assert order == sorted(order)
    assert "facts.txt" in workflow.split("- name: Job summary\n", 1)[1].split("- name:", 1)[0]


def test_screenshot_capture_detects_guest_render_node_failure():
    """Don't continue into a login timeout when xfwl4 reports NoRenderNode."""
    script = (REPO / "scripts" / "capture-screenshots.py").read_text()
    check = script.index("NoRenderNode")
    login = script.index("user = shell.session_user()")
    assert check < login


def test_xfwl4_without_render_node_draft_is_conditional():
    """Only keep the upstream report relevant if virgl still fails."""
    pipeline = (REPO / "docs" / "ci-and-iso-pipeline.md").read_text()
    report = (REPO / "docs" / "upstream" / "xfwl4-4.21.1-no-render-node.md").read_text()
    assert "NoRenderNode" in pipeline
    assert "xfwl4 4.21.1" in pipeline
    assert "GbmGlesBackend" in report
    assert "virtio-vga" in report and "virgl" in report
    assert "not filed" in report
    assert "render node is present" in report
    assert "session starts" in report


def test_live_session_name_comes_from_the_payload_image():
    """The live ISO must take its session name from the payload image, not hard-code one.

    The ISO is built from the last published image. That image called the
    session xfce-wayland before the source build and xfwl4 after it. With a
    fixed name that the image does not have, the display manager would start
    the wrong session without reporting an error (run 45545036042: GNOME Shell
    on screen, no XFCE_LINUX_SESSION_READY). configure-live.sh must pick the name from the
    image and stop when the image has no XFCE Wayland session.
    """
    text = (REPO / "xfce-linux" / "src" / "configure-live.sh").read_text()
    assert "for candidate in xfwl4 xfce-wayland; do" in text
    assert "/usr/share/wayland-sessions/${candidate}.desktop" in text
    assert "[initial_session]" in text and "LIVE_EXEC" in text
    # Both payloads work: greetd.service in the image selects greetd, else GDM.
    assert "if [ -f /usr/lib/systemd/system/greetd.service ]; then" in text
    assert text.index("greetd.service ]; then") < text.index("/etc/greetd/config.toml") < text.index("else\n    DISPLAY_MANAGER=gdm")
    gdm = text[text.index("DISPLAY_MANAGER=gdm") :]
    for line in (
        "AutomaticLoginEnable=True",
        "AutomaticLogin=liveuser",
        "FallbackSession=${LIVE_SESSION}",
        "DefaultSession=${LIVE_SESSION}",
        "WaylandEnable=True",
    ):
        assert line in gdm
    assert "/etc/gdm/custom.conf" in gdm
    assert 'echo "Display manager configured: ${DISPLAY_MANAGER}"' in text
    assert "FallbackSession=xfwl4" not in text
    assert "Session=${LIVE_SESSION}" in text and "XSession=${LIVE_SESSION}" in text
    # No fixed session name is left in the greetd or AccountsService config.
    assert "DefaultSession=xfwl4" not in text and "\nSession=xfwl4" not in text
    # A payload with neither session stops the build.
    block = text[text.index('if [ -z "${LIVE_SESSION}" ]; then') :][:300]
    assert "exit 1" in block


def test_iso_is_signed_only_from_main():
    """A manual run on a branch must not sign the ISO (#296)."""
    workflow = (REPO / ".github/workflows/build-iso.yml").read_text()
    for name in ("Install cosign", "Sign ISO (cosign keyless)"):
        step = workflow.split(f"- name: {name}\n", 1)[1].split("- name:", 1)[0]
        condition = re.search(r"^\s+if: (.*)$", step, re.M)
        assert condition, f"{name} has no condition"
        assert "github.ref == 'refs/heads/main'" in condition.group(1), name
        assert "||" not in condition.group(1), name
    signing = workflow.split("cosign verify-blob", 1)[1].split("- name:", 1)[0]
    assert "build-iso\\.yml@refs/heads/main$" in signing


def test_iso_workflows_never_use_r2():
    """No R2 anywhere: ISOs stay in GitHub Actions; user media comes from ghcr.io."""
    for name in ("build-iso.yml", "promote-stable.yml"):
        workflow = (REPO / ".github/workflows" / name).read_text()
        for word in ("rclone", "R2_", "Cloudflare"):
            assert word not in workflow, f"{name}: {word}"


def test_source_tracker_keeps_no_token_in_the_checkout():
    """track-bst-sources.yml runs `just bst source track`, which mounts the
    checkout into the privileged bst2 container. A token that
    actions/checkout stores in .git/config is readable there, so the
    checkout stores none and the push step authenticates by itself."""
    workflow = (REPO / ".github" / "workflows" / "track-bst-sources.yml").read_text()
    checkout = workflow[workflow.index("- name: Checkout"):workflow.index("- name: Setup Just")]
    assert "persist-credentials: false" in checkout
    assert "token:" not in checkout
    track = workflow.index("just bst source track")
    assert workflow.index("gh auth setup-git") > track


def test_container_derives_base_image_from_payload_ref():
    """brussels#298: the live root must come from the payload's channel, not
    the Containerfile default (:latest), or a stable ISO boots a nightly
    kernel and initramfs."""
    justfile = (REPO / "iso.justfile").read_text()
    assert re.search(r'^container target payload_ref=""', justfile, re.M)
    assert re.search(r"just [^\n]*container \{\{target\}\} \"\$\{PAYLOAD_REF\}\"", justfile)
    assert "BASE_IMAGE='{{payload_ref}}'" in justfile


def test_installer_is_built_in_without_a_flatpak_remote():
    """The installer comes from the digest-pinned OCI bundle, never from the
    tuna-os Flatpak remote (tunaos.org/flatpak), which TunaOS does not use."""
    assert re.search(r"ARG INSTALLER_OCI_DIGEST=sha256:[0-9a-f]{64}\n", CONTAINERFILE)
    assert f"ARG INSTALLER_REF=app/{INSTALLER_APP}/x86_64/master" in CONTAINERFILE
    assert "flatpak build-import-bundle --oci" in CONTAINERFILE
    assert "file:///installer-repo" in INSTALL_FLATPAKS
    assert "flatpak remote-delete --system --force installer-local" in INSTALL_FLATPAKS
    for path in [REPO / TARGET / "Containerfile", *sorted(q for q in SRC.rglob("*") if q.is_file())]:
        body = path.read_text(encoding="utf-8", errors="replace")
        assert "tunaos.org/flatpak" not in body, path
        assert "tuna-os.flatpakrepo" not in body, path


def test_installer_bundle_includes_fisherman_var_tmp_fix():
    """brussels#283: the pinned installer bundle must not revert to the
    2026-11-25 digest whose bundled fisherman predates tuna-os/fisherman#530."""
    pre_530_digest = "sha256:f64327d6f26e841d378062c691b3b716a6e8479352a3a8eee9812c6dea912c63"
    assert pre_530_digest not in CONTAINERFILE


def test_e2e_workflows_tolerate_readonly_token():
    """brussels#283: fork and bot PRs get a read-only GITHUB_TOKEN, so
    screenshot uploads and the PR result comment must skip 403 cleanly
    instead of adding a second ##[error] annotation."""
    for name in ("test-luks-install.yml", "test-plain-install.yml"):
        text = (REPO / ".github" / "workflows" / name).read_text()
        assert "Resource not accessible by integration" in text, name
        assert "=== 403" in text, name
        assert "Skipping PR comment" in text, name


def test_install_gates_use_the_shipped_installer_config():
    """The e2e install gates must install with the recipe the ISO ships
    (/etc/bootc-installer), not a CI-only copy (#299), and must not repair
    the installed system after fisherman runs."""
    scripts = REPO / "scripts"
    for path in sorted(p for p in scripts.glob("*-install-qemu.sh") if p.name != "lib-install-qemu.sh"):
        text = path.read_text()
        assert "composeFsBackend" not in text, f"{path.name} sets composeFsBackend literally"
        assert not re.search(r'"?bootloader"?\s*[:=]', text), f"{path.name} sets bootloader literally"
        assert "lib_build_recipe" in text, f"{path.name} must build its recipe from the shipped config"
    lib = (scripts / "lib-install-qemu.sh").read_text()
    assert "/etc/bootc-installer/recipe.json" in lib
    assert "go build" not in lib, "the gates must run the fisherman shipped on the ISO, not build one"
    assert "/usr/local/bin/fisherman" in lib
    assert not (scripts / "fisherman-install.sh").exists(), "fisherman must run directly, not through a repairing wrapper"


def test_install_gates_forward_the_journal_to_the_serial_console():
    """Both boot gates read "Started greetd.service" from the serial log.
    systemd stops its status output when the serial getty takes the console,
    so each installed boot entry must forward the journal there (#484)."""
    for name in ("plain-install-qemu.sh", "luks-install-qemu.sh"):
        text = (REPO / "scripts" / name).read_text()
        patches = [line for line in text.splitlines() if "console=ttyS0" in line and "sed -i" in line]
        assert patches, f"{name} patches no boot entry"
        for line in patches:
            assert "systemd.journald.forward_to_console=1" in line, f"{name}: {line.strip()}"


def test_the_live_host_name_is_in_the_image_and_not_written_at_boot():
    """systemd reads /etc/hostname before tmpfiles run, and NetworkManager does
    not rename the host, so a file that tmpfiles write is too late."""
    final = CONTAINERFILE[CONTAINERFILE.index("FROM ${BASE_IMAGE}\n", CONTAINERFILE.index("AS live-hostname")) :]
    copied = final.index("COPY --from=live-hostname --chmod=0644 /out/hostname /etc/hostname")
    assert "SIBLING_LIVE_HOSTNAME" in CONTAINERFILE
    # Podman mounts its own /etc/hostname during RUN.
    assert "\nRUN " not in final[copied:]
    assert "/etc/hostname" not in CONFIGURE_LIVE
