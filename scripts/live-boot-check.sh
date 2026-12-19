#!/usr/bin/bash
# Boot a live ISO under QEMU (UEFI + serial) and require the live environment
# and the XFCE session to come up. Used by build-iso.yml (published payload)
# and by build-multirunner.yml boot_test (payload built from the branch).
#
# Usage: live-boot-check.sh <iso>
# Writes /tmp/serial.log and ./screenshot.png. Exits non-zero unless
# XFCE_LINUX_LIVE_READY and XFCE_LINUX_SESSION_READY appear and the branding
# verdict is not FAIL (OK is required outside pull requests).
set -euo pipefail
ISO="${1:?usage: live-boot-check.sh <iso>}"
GITHUB_EVENT_NAME="${GITHUB_EVENT_NAME:-}"
sudo apt-get install -y qemu-system-x86 ovmf socat imagemagick -qq
EFI_CODE=""
for f in /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_CODE.fd /usr/share/edk2/ovmf/OVMF_CODE.fd; do
  [ -f "$f" ] && EFI_CODE="$f" && break
done
for f in /usr/share/OVMF/OVMF_VARS_4M.fd /usr/share/OVMF/OVMF_VARS.fd /usr/share/edk2/ovmf/OVMF_VARS.fd; do
  if [ -f "$f" ]; then cp "$f" /tmp/EFI_VARS.fd; break; fi
done
PFLASH=()
[ -n "$EFI_CODE" ] && [ -f /tmp/EFI_VARS.fd ] && \
  PFLASH+=(-drive "if=pflash,format=raw,readonly=on,file=$EFI_CODE" \
           -drive "if=pflash,format=raw,file=/tmp/EFI_VARS.fd")
sudo qemu-system-x86_64 \
  -machine type=q35,accel=kvm -cpu host -m 4G -smp 2 \
  "${PFLASH[@]}" -cdrom "$ISO" -boot d \
  -monitor unix:/tmp/qemu-monitor.sock,server,nowait \
  -serial file:/tmp/serial.log -display none -daemonize
for i in $(seq 1 30); do [ -S /tmp/qemu-monitor.sock ] && break; sleep 2; done
for i in $(seq 1 60); do
  sudo grep -q "XFCE_LINUX_LIVE_READY" /tmp/serial.log 2>/dev/null && { echo "==> Ready after $((i*5))s"; break; }
  [ "$i" -eq 60 ] && echo "WARNING: ready token not seen after 5m" || true
  sleep 5
done
# Session smoke test: session-ready.service (configure-live.sh)
# reports once xfwl4, xfce4-session, xfce4-panel and xfdesktop run.
for i in $(seq 1 60); do
  sudo grep -qE "XFCE_LINUX_SESSION_(READY|FAILED)" /tmp/serial.log 2>/dev/null && break
  sleep 5
done
# The branding contract unit (xfce-linux/branding.bst, rendered from
# tunaos.toml) prints its verdict at boot; give it a minute.
for i in $(seq 1 12); do
  sudo grep -qE "TUNAOS_BRANDING_(OK|FAIL)" /tmp/serial.log 2>/dev/null && break
  sleep 5
done
echo "screendump /tmp/screenshot.ppm" | sudo socat - UNIX-CONNECT:/tmp/qemu-monitor.sock || true
sleep 2
sudo test -f /tmp/screenshot.ppm && \
  { sudo convert /tmp/screenshot.ppm screenshot.png 2>/dev/null || sudo cp /tmp/screenshot.ppm screenshot.png; }
echo "quit" | sudo socat - UNIX-CONNECT:/tmp/qemu-monitor.sock || true
sudo grep -qE "XFCE_LINUX_LIVE_READY|Finished live-ready\.service" /tmp/serial.log || \
  { echo "ERROR: Live environment did not reach ready state"; sudo tail -50 /tmp/serial.log; exit 1; }
sudo grep -q "XFCE_LINUX_SESSION_READY" /tmp/serial.log || \
  { echo "ERROR: the XFCE session did not come up"; sudo grep -A40 "XFCE_LINUX_SESSION_FAILED" /tmp/serial.log || sudo tail -50 /tmp/serial.log; exit 1; }
# The booted system must show the brand tunaos.toml gives it.
verdict="$(sudo grep -aoE "TUNAOS_BRANDING_(OK|FAIL)[^\r]*" /tmp/serial.log | tail -1 || true)"
echo "branding: ${verdict:-absent}"
# A pull request boots its ISO on the published image, which may
# predate the contract: there a missing verdict is a warning, and
# only a FAIL blocks. Everywhere else the verdict must be OK.
if [[ -z "$verdict" && "${GITHUB_EVENT_NAME}" == pull_request ]]; then
  echo "::warning::the payload image prints no branding verdict (published before the contract)"
elif [[ "$verdict" != TUNAOS_BRANDING_OK* ]]; then
  echo "ERROR: branding contract ${verdict:-printed no verdict}"
  sudo grep -a -E "^\s+(ok|skip|FAIL):|Branding of" /tmp/serial.log | tail -20 || true
  exit 1
fi
