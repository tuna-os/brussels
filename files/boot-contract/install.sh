#!/usr/bin/bash
# Install the contract of this directory into the root $1. The image
# (elements/xfce-linux/boot-contract.bst) and the pull request check of
# .github/workflows/boot-gate.yml both use it, so they install the same files.
set -eu

root="${1:?usage: install.sh <root>}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="${root%/}"
units="$root/usr/lib/systemd"

install -Dm755 "$here/brussels-boot-contract" "$root/usr/libexec/brussels/boot-contract"
install -Dm644 "$here/brussels-boot-contract.service" "$units/system/brussels-boot-contract.service"
install -Dm644 "$here/brussels-boot-contract.preset" "$units/system-preset/10-brussels-boot-contract.preset"
install -d "$units/system/graphical.target.wants"
ln -sf ../brussels-boot-contract.service "$units/system/graphical.target.wants/brussels-boot-contract.service"
