#!/usr/bin/bash
# scripts/lib-install-qemu.sh
# Shared orchestration logic for E2E install tests via fisherman.
# Provides common functions for plain and LUKS-encrypted installs via SSH into
# live QEMU VM.
#
# Sourced by: plain-install-qemu.sh, luks-install-qemu.sh
# Expected environment variables (set by caller):
#   TARGET: path to target directory (contains payload_ref)
#   SSH_PORT: SSH port for QEMU VM
#   MONITOR_LIVE: path to QEMU monitor socket
#   RECIPE_PATH: destination path for recipe in /tmp on VM
#   INSTALL_TYPE: string for logging (e.g., "plain" or "LUKS")
#   DISK: disk device (typically /dev/vda)
# Set by lib_build_recipe from the config shipped on the ISO:
#   COMPOSEFS_BACKEND: true/false (recipe.json composeFsBackend)

set -euo pipefail

# ─────────────────────────────────────────────────────────────────────────
# SSH/SCP Configuration
# ─────────────────────────────────────────────────────────────────────────

SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=5 -o PreferredAuthentications=password -o ServerAliveInterval=30 -o ServerAliveCountMax=20"
SSH="sshpass -p live ssh $SSH_OPTS liveuser@127.0.0.1 -p ${SSH_PORT}"
SCP="sshpass -p live scp $SSH_OPTS -P ${SSH_PORT}"

# The account that the test recipe creates. installed-login-qemu.sh logs in to
# the installed system with it.
INSTALL_USER="${INSTALL_USER:-tester}"
INSTALL_PASSWORD="${INSTALL_PASSWORD:-testpassword}"

# ─────────────────────────────────────────────────────────────────────────
# Common Image Resolution
# ─────────────────────────────────────────────────────────────────────────

lib_resolve_install_image() {
	# Install from the embedded OCI layout that the live media binds in
	# media-input.json, as the graphical installer does. A missing or
	# malformed receipt fails the test; there is no registry fallback.
	# It runs in a command substitution, where set -e does not apply, so the
	# jq status is the function status.
	local media
	media=$($SSH 'cat /etc/bootc-installer/media-input.json') || return 1
	echo "Using the embedded media source from media-input.json." >&2
	jq -er '.image | select(length > 0)' <<<"${media}"
}

# ─────────────────────────────────────────────────────────────────────────
# Shipped installer config -> test recipe
# ─────────────────────────────────────────────────────────────────────────

# Read the installer config baked into the live ISO. The gate must install
# with what a user's graphical installer would use, so nothing about the
# backend, bootloader, filesystem or target ref is decided in this repo.
lib_shipped_recipe() {
	SHIPPED_RECIPE=$($SSH 'cat /etc/bootc-installer/recipe.json') || return 1
	SHIPPED_IMAGES=$($SSH 'cat /etc/bootc-installer/images.json') || return 1
}

# lib_build_recipe <out-file> <hostname> <encryption-json> <install-image>
# Writes the test recipe to <out-file> and sets COMPOSEFS_BACKEND. Only disk,
# hostname, encryption and the values of the account are test-specific. The
# shipped images.json decides if there is an account: the installer asks for
# one unless needs_user_creation is false.
lib_build_recipe() {
	local out="$1" hostname="$2" encryption="$3" install_image="$4"
	lib_shipped_recipe
	local entry
	entry=$(jq -ce '.default_image as $d | (.images | map(select(.imgref == $d))[0]) // .images[0]' \
		<<<"${SHIPPED_IMAGES}") || return 1
	COMPOSEFS_BACKEND=$(jq -er '.composeFsBackend | tostring' <<<"${SHIPPED_RECIPE}") || return 1
	local entry_composefs
	entry_composefs=$(jq -er '.composefs | tostring' <<<"${entry}") || return 1
	if [[ "${COMPOSEFS_BACKEND}" != "${entry_composefs}" ]]; then
		echo "recipe.json composeFsBackend=${COMPOSEFS_BACKEND} disagrees with images.json composefs=${entry_composefs}" >&2
		return 1
	fi
	echo "Shipped config: composeFsBackend=${COMPOSEFS_BACKEND}" >&2
	jq -n \
		--argjson recipe "${SHIPPED_RECIPE}" \
		--argjson entry "${entry}" \
		--argjson encryption "${encryption}" \
		--arg disk "${DISK}" \
		--arg hostname "${hostname}" \
		--arg install_image "${install_image}" \
		--arg username "${INSTALL_USER}" \
		--arg password "${INSTALL_PASSWORD}" '
		{
			disk: $disk,
			filesystem: $entry.filesystem,
			bootloader: (if $recipe.bootloader == "grub" then "grub2" else $recipe.bootloader end),
			composeFsBackend: $recipe.composeFsBackend,
			hostname: $hostname,
			encryption: $encryption,
			flatpaks: []
		}
		+ (if $entry.needs_user_creation == false then {}
			else {user: {username: $username, fullname: "Test User", password: $password, groups: ["wheel"]}} end)
		+ (if $recipe.composeFsBackend
			# Composefs: install from the embedded media OCI layout.
			then {image: $install_image}
			# bootcDirect: an empty image selects the source bound in
			# media-input.json; targetImgref is the day-2 update ref.
			else {image: "", targetImgref: $recipe.imgref} end)' >"${out}"
}

# ─────────────────────────────────────────────────────────────────────────
# Scratch Disk Mount
# ─────────────────────────────────────────────────────────────────────────

lib_mount_scratch_disk() {
	echo "Mounting scratch disk (/dev/vdb) over /var/tmp..." >&2
	$SSH 'sudo bash -c "
    mkfs.ext4 -F /dev/vdb >/dev/null
    umount /var/tmp 2>/dev/null || true
    mount /dev/vdb /var/tmp
    echo \"/var/tmp is now disk-backed on /dev/vdb\"
"'
}

# ─────────────────────────────────────────────────────────────────────────
# Composefs Path: Podman-based install
# ─────────────────────────────────────────────────────────────────────────

# fisherman's OCI export bind-mounts the target scratch over the host /var/tmp
# for the whole install (tuna-os/fisherman#505, fixed in #530, which the
# bundled Flatpak predates). Run it in a private mount namespace so the bind is
# invisible to other processes and vanishes on exit; fall back to the old
# host-wide bind where unshare cannot make one.
lib_fisherman_cmd() {
	local bin="$1" recipe="$2"
	echo "if sudo unshare --mount --propagation private true 2>/dev/null; then sudo unshare --mount --propagation private ${bin} ${recipe}; else echo '==> WARNING: no private mount namespace; fisherman /var/tmp bind is host-wide' >&2; sudo ${bin} ${recipe}; fi"
}

lib_run_composefs_install() {
	local recipe_tmp="$1"
	local recipe_dest="$2"
	
	$SCP "${recipe_tmp}" liveuser@127.0.0.1:"${recipe_dest}"
	echo "Uploaded recipe — running fisherman (takes several minutes)..." >&2
	# A non-zero exit from fisherman fails the gate; nothing repairs the target.
	$SSH "$(lib_fisherman_cmd /usr/local/bin/fisherman "${recipe_dest}")"
}

# ─────────────────────────────────────────────────────────────────────────
# Ostree Path: bootcDirect (the fisherman shipped on the ISO)
# ─────────────────────────────────────────────────────────────────────────

lib_run_bootcdirect_install() {
	local recipe_tmp="$1"
	local recipe_dest="$2"

	# Use the fisherman the ISO ships, exactly as the graphical installer
	# does. The old path built a separate binary from a local checkout that
	# CI never provides and the user never installs.
	echo "Uploaded recipe — running the shipped fisherman (bootcDirect, takes several minutes)..." >&2
	$SCP "${recipe_tmp}" liveuser@127.0.0.1:"${recipe_dest}"
	if ! $SSH "$(lib_fisherman_cmd /usr/local/bin/fisherman "${recipe_dest}")"; then
		echo "=== INSTALL FAILURE DIAGNOSTICS ===" >&2
		echo "--- dmesg ---" >&2
		$SSH 'sudo dmesg | tail -n 100' || true
		echo "--- journalctl ---" >&2
		$SSH 'sudo journalctl -n 100 --no-pager' || true
		echo "--- systemd-oomd status ---" >&2
		$SSH 'sudo systemctl status systemd-oomd --no-pager' || true
		exit 1
	fi
}

# ─────────────────────────────────────────────────────────────────────────
# Execute Install (dispatches to composefs or bootcDirect)
# ─────────────────────────────────────────────────────────────────────────

lib_execute_install() {
	local recipe_tmp="$1"
	local recipe_dest="$2"
	if [[ "${COMPOSEFS_BACKEND}" == "true" ]]; then
		lib_run_composefs_install "${recipe_tmp}" "${recipe_dest}"
	else
		lib_run_bootcdirect_install "${recipe_tmp}" "${recipe_dest}"
	fi
}

# ─────────────────────────────────────────────────────────────────────────
# QEMU Monitor Shutdown
# ─────────────────────────────────────────────────────────────────────────

lib_shutdown_qemu() {
	echo "Install complete. Shutting down live QEMU..." >&2
	SOCAT_PREFIX=""
	if ! test -w "${MONITOR_LIVE}" 2>/dev/null; then SOCAT_PREFIX="sudo"; fi
	echo "system_powerdown" | $SOCAT_PREFIX socat - "UNIX-CONNECT:${MONITOR_LIVE}" 2>/dev/null || true
	sleep 5
	echo "quit" | $SOCAT_PREFIX socat - "UNIX-CONNECT:${MONITOR_LIVE}" 2>/dev/null || true
}
