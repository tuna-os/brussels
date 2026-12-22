#!/usr/bin/bash
# scripts/check-empty-passwords.sh
# Read /etc/passwd and /etc/shadow of an image on stdin and fail if an account
# has an empty password field: that is a login with no password (brussels#290).

set -euo pipefail

awk -F: '
	$1 == "root" { root = 1 }
	NF > 1 && $2 == "" { print "account with an empty password: " $1; bad = 1 }
	END {
		if (!root) { print "no root entry: the account files were not read"; exit 2 }
		exit bad
	}' >&2
