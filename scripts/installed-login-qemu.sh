#!/usr/bin/bash
# scripts/installed-login-qemu.sh
# Log in over SSH to the installed system in QEMU, as the account that the
# test recipe created, and use sudo with its password. The image ships no
# account, so this is the proof that an install has one that works
# (brussels#290).

set -euo pipefail

if [[ $# -lt 1 ]]; then
	echo "Usage: $0 <ssh_port>" >&2
	exit 1
fi

SSH_PORT="$1"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=scripts/lib-install-qemu.sh
source "${SCRIPT_DIR}/lib-install-qemu.sh"

# shellcheck disable=SC2086 # SSH_OPTS is a list of options
login() { sshpass -p "${INSTALL_PASSWORD}" ssh $SSH_OPTS -p "${SSH_PORT}" "${INSTALL_USER}@127.0.0.1" "$@"; }

echo "Logging in to the installed system as ${INSTALL_USER}..."
LOGIN_ERROR=""
for _ in $(seq 1 "${LOGIN_ATTEMPTS:-24}"); do
	if LOGIN_ERROR=$(login true 2>&1); then
		LOGIN_ERROR=""
		break
	fi
	LOGIN_ERROR="${LOGIN_ERROR:-ssh failed with no message}"
	sleep "${LOGIN_DELAY:-5}"
done
if [[ -n "${LOGIN_ERROR}" ]]; then
	echo "ERROR: ${INSTALL_USER} cannot log in to the installed system: ${LOGIN_ERROR}" >&2
	exit 1
fi

# shellcheck disable=SC2016 # $HOME is the home on the installed system
login 'id && test -w "$HOME"' || {
	echo "ERROR: ${INSTALL_USER} has no home directory it can write to" >&2
	exit 1
}

# sudo reads the password from stdin (-S) and must accept it.
ACCOUNTS=$(login "sudo -k -S -p '' cat /etc/passwd /etc/shadow" <<<"${INSTALL_PASSWORD}") || {
	echo "ERROR: ${INSTALL_USER} cannot use sudo" >&2
	exit 1
}
echo "${INSTALL_USER} logged in and used sudo."

# With no password given (-n), sudo must refuse. As below, this only warns,
# because the published image can be older; `just lint` fails on the new one.
if login 'sudo -k -n true' 2>/dev/null; then
	echo "::warning::sudo asks for no password in the installed image"
else
	echo "sudo asks for the password."
fi

# The ISO of a pull request holds the published image, which can be older than
# this tree. So this only warns; `just lint` fails on the image that is built.
if ! "${SCRIPT_DIR}/check-empty-passwords.sh" <<<"${ACCOUNTS}"; then
	echo "::warning::the installed image has an account with an empty password"
fi
