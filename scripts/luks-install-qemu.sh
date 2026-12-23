#!/usr/bin/bash
# scripts/luks-install-qemu.sh
# Run fisherman with LUKS-encrypted recipe via SSH into the live QEMU VM.
# Uses shared orchestration from lib-install-qemu.sh.

set -euo pipefail

if [[ $# -lt 4 ]]; then
	echo "Usage: $0 <target> <luks_passphrase> <ssh_port> <monitor_live_socket>" >&2
	exit 1
fi

TARGET="$1"
PASSPHRASE="$2"
SSH_PORT="$3"
MONITOR_LIVE="$4"

DISK="/dev/vda"

# Source shared library
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/lib-install-qemu.sh"

# Resolve install image (offline or network)
INSTALL_IMAGE=$(lib_resolve_install_image)

# Mount scratch disk
lib_mount_scratch_disk

# Generate recipe with LUKS encryption config
RECIPE_TMP=$(mktemp /tmp/luks-recipe-XXXXXX.json)
trap 'rm -f "${RECIPE_TMP}"' EXIT

ENCRYPTION=$(jq -nc --arg p "${PASSPHRASE}" '{type: "luks-passphrase", passphrase: $p}')
# Backend, bootloader, filesystem and target ref come from the config shipped
# on the ISO (/etc/bootc-installer); only disk, hostname and encryption are set here.
lib_build_recipe "${RECIPE_TMP}" "xfce-linux-luks-test" "${ENCRYPTION}" "${INSTALL_IMAGE}"

# Execute install
lib_execute_install "${RECIPE_TMP}" "/tmp/luks-recipe.json"

# Patch BLS entries for dual serial+VT console and LUKS unlock. The journal goes
# to the console for the reason plain-install-qemu.sh gives: without it,
# "Started greetd.service" can be missing from the serial log that
# luks-unlock.py reads.
echo "Patching BLS entries to enable dual serial+VT console and LUKS unlock..." >&2
$SSH 'sudo bash -c "
    set -euo pipefail
    BOOT_PART=\"/dev/vda1\"
    LUKS_PART=\"/dev/vda2\"
    if ls /dev/vda3 >/dev/null 2>&1; then
        echo \"Detected 3 partitions layout (separate boot partition for GRUB)\"
        BOOT_PART=\"/dev/vda2\"
        LUKS_PART=\"/dev/vda3\"
    fi
    LUKS_UUID=\$(cryptsetup luksUUID \"\$LUKS_PART\" 2>/dev/null || echo \"\")
    TMP=\$(mktemp -d)
    trap \"umount \$TMP 2>/dev/null || true; rmdir \$TMP\" EXIT
    mount \"\$BOOT_PART\" \$TMP
    COUNT=0
    for entry in \$TMP/loader/entries/*.conf \$TMP/EFI/loader/entries/*.conf; do
        [[ -f \"\$entry\" ]] || continue
        if grep -q \"^options \" \"\$entry\" && ! grep -q \"console=tty0\" \"\$entry\"; then
            if [[ -n \"\$LUKS_UUID\" ]]; then
                sed -i \"s|^options .*|& console=tty0 console=ttyS0 systemd.journald.forward_to_console=1 rd.luks.name=\${LUKS_UUID}=root|\" \"\$entry\"
            else
                sed -i \"s|^options .*|& console=tty0 console=ttyS0 systemd.journald.forward_to_console=1|\" \"\$entry\"
            fi
            COUNT=\$((COUNT+1))
            echo \"  patched: \$(basename \$entry)\"
        fi
    done
    echo \"BLS patch: \$COUNT entries updated\"
"'

# Shutdown QEMU
lib_shutdown_qemu
