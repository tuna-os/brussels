#!/usr/bin/bash
# scripts/plain-install-qemu.sh
# Run fisherman with a plain (unencrypted) recipe via SSH into the live QEMU VM.
# Uses shared orchestration from lib-install-qemu.sh.

set -euo pipefail

if [[ $# -lt 3 ]]; then
	echo "Usage: $0 <target> <ssh_port> <monitor_live_socket>" >&2
	exit 1
fi

TARGET="$1"
SSH_PORT="$2"
MONITOR_LIVE="$3"

DISK="/dev/vda"

# Source shared library
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/lib-install-qemu.sh"

# Resolve install image (offline or network)
INSTALL_IMAGE=$(lib_resolve_install_image)

# Mount scratch disk
lib_mount_scratch_disk

# Generate recipe with plain (no encryption) config
RECIPE_TMP=$(mktemp /tmp/plain-recipe-XXXXXX.json)
trap 'rm -f "${RECIPE_TMP}"' EXIT

ENCRYPTION='{"type": "none"}'
# Backend, bootloader, filesystem and target ref come from the config shipped
# on the ISO (/etc/bootc-installer); only disk, hostname and encryption are set here.
lib_build_recipe "${RECIPE_TMP}" "xfce-linux-plain-test" "${ENCRYPTION}" "${INSTALL_IMAGE}"

# Execute install
lib_execute_install "${RECIPE_TMP}" "/tmp/plain-recipe.json"

# Patch BLS entries for dual serial+VT console. systemd stops its status
# output on the console when the Type=idle serial getty takes the console,
# which can occur before greetd starts. Forward the journal to the console so
# that "Started greetd.service" always reaches the serial log that
# plain-wait-boot reads.
# PLAIN_EXTRA_KARGS (opt-in, e.g. systemd.debug_shell=ttyS1 for
# scripts/capture-screenshots.py) is appended to every patched entry.
EXTRA_KARGS="${PLAIN_EXTRA_KARGS:-}"
echo "Patching BLS entries to enable dual serial+VT console and journal forwarding..." >&2
$SSH 'sudo bash -c "
    set -euo pipefail
    BOOT_PART=\"/dev/vda1\"
    if ls /dev/vda3 >/dev/null 2>&1; then
        echo \"Detected 3 partitions layout (separate boot partition for GRUB)\"
        BOOT_PART=\"/dev/vda2\"
    fi
    TMP=\$(mktemp -d)
    trap \"umount \$TMP 2>/dev/null || true; rmdir \$TMP\" EXIT
    mount \"\$BOOT_PART\" \$TMP
    COUNT=0
    for entry in \$TMP/loader/entries/*.conf \$TMP/EFI/loader/entries/*.conf; do
        [[ -f \"\$entry\" ]] || continue
        if grep -q \"^options \" \"\$entry\" && ! grep -q \"console=tty0\" \"\$entry\"; then
            sed -i \"s|^options .*|& console=tty0 console=ttyS0 systemd.journald.forward_to_console=1'"${EXTRA_KARGS:+ $EXTRA_KARGS}"'|\" \"\$entry\"
            COUNT=\$((COUNT+1))
            echo \"  patched: \$(basename \$entry)\"
        fi
    done
    echo \"BLS patch: \$COUNT entries updated\"
"'

# Shutdown QEMU
lib_shutdown_qemu
