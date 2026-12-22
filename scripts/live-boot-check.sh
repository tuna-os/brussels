#!/usr/bin/bash
# Boot a live ISO under QEMU (UEFI + serial) and require the live environment,
# the XFCE session and the branding verdict to come up. build-iso.yml
# runs it on the published payload, and build-multirunner.yml (boot_test) on one
# built from a branch.
#
# Usage: xvfb-run -a -s '-screen 0 3840x2160x24' live-boot-check.sh <iso>
#
# xfwl4 has no software rendering path: it refuses a GPU without a render node
# (NoRenderNode), and GDM then returns to its greeter (#350). So the VM gets a
# virgl GPU. QEMU draws it with its SDL window in Xvfb, and Mesa llvmpipe does
# the work on the host. egl-headless on vgem does not work here: see
# docs/ci-and-iso-pipeline.md.
#
# Writes ./serial.log, ./qemu.log and ./screenshot.png.
set -euo pipefail

ISO="${1:?usage: live-boot-check.sh <iso>}"
: "${DISPLAY:?run this script in an X server, for example with xvfb-run}"
export LIBGL_ALWAYS_SOFTWARE=1 GBM_ALWAYS_SOFTWARE=1
SERIAL=serial.log
VM_NAME=brussels-live
work="$(mktemp -d)"
: > "$SERIAL"

first_file() {
  local f
  for f in "$@"; do
    if [ -f "$f" ]; then echo "$f"; return 0; fi
  done
  echo "ERROR: none of these files exists: $*" >&2
  return 1
}
ovmf_code="$(first_file /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_CODE.fd /usr/share/edk2/ovmf/OVMF_CODE.fd)"
ovmf_vars="$(first_file /usr/share/OVMF/OVMF_VARS_4M.fd /usr/share/OVMF/OVMF_VARS.fd /usr/share/edk2/ovmf/OVMF_VARS.fd)"
cp "$ovmf_vars" "$work/vars.fd"

qemu-system-x86_64 \
  -name "$VM_NAME" -machine type=q35,accel=kvm -cpu host -m 4G -smp 2 \
  -drive "if=pflash,format=raw,readonly=on,file=$ovmf_code" \
  -drive "if=pflash,format=raw,file=$work/vars.fd" \
  -cdrom "$ISO" -boot d \
  -vga none -device virtio-vga-gl,xres=1280,yres=800 -display sdl,gl=on \
  -monitor none -serial "file:$SERIAL" > qemu.log 2>&1 &
qemu_pid=$!
trap 'kill "$qemu_pid" 2>/dev/null || true; wait "$qemu_pid" 2>/dev/null || true; rm -rf "$work"' EXIT

# wait_for <extended regex> <seconds>: 0 when the serial log has the pattern.
wait_for() {
  local end=$((SECONDS + $2))
  while ((SECONDS < end)); do
    if grep -aqE "$1" "$SERIAL"; then return 0; fi
    if ! kill -0 "$qemu_pid" 2>/dev/null; then
      echo "ERROR: QEMU ended during the boot check"
      tail -n 50 qemu.log
      return 2
    fi
    sleep 5
  done
  return 1
}

screenshot() {
  # With virgl the monitor command `screendump` has no surface to read.
  local window
  window="$(xwininfo -root -tree | grep -oE "0x[0-9a-f]+ \"QEMU \(${VM_NAME}-0\)" | head -n 1 | cut -d' ' -f1)"
  if [ -n "$window" ]; then
    timeout 60 import -silent -window "$window" +repage png:screenshot.png
  fi
}

fail() {
  echo "ERROR: $1"
  screenshot || echo "WARNING: no screenshot"
  tail -n 80 "$SERIAL"
  exit 1
}

wait_for 'XFCE_LINUX_LIVE_READY' 300 || fail "Live environment did not reach ready state"
echo "==> Live environment ready after ${SECONDS}s"

# session-ready.service (configure-live.sh) reports once xfwl4, xfce4-session,
# xfce4-panel and xfdesktop run, or after 4 minutes with the process list.
wait_for 'XFCE_LINUX_SESSION_(READY|FAILED)' 300 || fail "the XFCE session did not come up: no report"
grep -aq "XFCE_LINUX_SESSION_READY" "$SERIAL" || fail "the XFCE session did not come up"
echo "==> XFCE session ready after ${SECONDS}s"

# The branding contract unit (xfce-linux/branding.bst, rendered from
# tunaos.toml) prints its verdict at boot. Give the desktop time to draw too.
wait_for 'TUNAOS_BRANDING_(OK|FAIL)' 60 || true
sleep 15
screenshot || echo "WARNING: no screenshot"

verdict="$(grep -aoE 'TUNAOS_BRANDING_(OK|FAIL)[^[:cntrl:]]*' "$SERIAL" | tail -n 1 || true)"
echo "branding: ${verdict:-absent}"
if [[ "$verdict" != TUNAOS_BRANDING_OK* ]]; then
  grep -aE '^\s+(ok|skip|FAIL):|Branding of' "$SERIAL" | tail -n 20 || true
  fail "branding contract ${verdict:-printed no verdict}"
fi
