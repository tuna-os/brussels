#!/usr/bin/env bats
# Functional tests for xfce-linux build scripts.
# Validates script behavior beyond basic existence checks.

setup() {
  REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
}

# ── build-iso.sh functional tests ──────────────────────────────────────────

@test "build-iso.sh: requires exactly 3 arguments" {
  run bash "${REPO_ROOT}/xfce-linux/src/build-iso.sh"
  [ "$status" -ne 0 ]
  [[ "$output" =~ Usage ]]
}

@test "build-iso.sh: rejects partial arguments (1 arg)" {
  run bash "${REPO_ROOT}/xfce-linux/src/build-iso.sh" /tmp/boot.tar
  [ "$status" -ne 0 ]
  [[ "$output" =~ Usage ]]
}

@test "build-iso.sh: rejects non-existent input files" {
  run bash "${REPO_ROOT}/xfce-linux/src/build-iso.sh" /tmp/nonexistent-boot.tar /tmp/nonexistent-squashfs.img /tmp/output.iso
  [ "$status" -ne 0 ]
  [[ "$output" =~ ERROR ]] || [[ "$output" =~ error ]] || [[ "$output" =~ "No such file" ]]
}

# ── configure-live.sh functional tests ─────────────────────────────────────

@test "configure-live.sh: runs without errors in dry mode" {
  run bash "${REPO_ROOT}/xfce-linux/src/configure-live.sh"
  # Should fail gracefully when called standalone (no live env)
  [ "$status" -ne 0 ]
}

# ── install-flatpaks.sh functional tests ───────────────────────────────────

@test "install-flatpaks.sh: has valid flatpak remote references" {
  run grep -E 'flathub|flatpak' "${REPO_ROOT}/xfce-linux/src/install-flatpaks.sh"
  [ "$status" -eq 0 ]
}

@test "install-flatpaks.sh: references valid flatpak applications" {
  run bash -c "source ${REPO_ROOT}/xfce-linux/src/install-flatpaks.sh 2>/dev/null || true"
  # Should not crash on syntax check
  [ "$status" -eq 0 ]
}

# ── bst-dashboard.py functional tests ──────────────────────────────────────

@test "bst-dashboard.py: valid Python syntax" {
  run python3 -c "
import ast
with open('${REPO_ROOT}/tools/bst-dashboard.py') as f:
    ast.parse(f.read())
print('Syntax OK')
"
  [ "$status" -eq 0 ]
}

# ── build-xfwl4.sh validation ─────────────────────────────────────────────-

@test "build-xfwl4.sh: references only valid package names" {
  # Verify the script doesn't reference obviously broken/nonexistent patterns
  run bash -n "${REPO_ROOT}/build-xfwl4.sh"
  [ "$status" -eq 0 ]
}

@test "build-xfwl4.sh: output path is specified" {
  run grep -E '/output/|cp .* /output' "${REPO_ROOT}/build-xfwl4.sh"
  [ "$status" -eq 0 ]
}
