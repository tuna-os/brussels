#!/usr/bin/bash
# scripts/check-sudo-rules.sh
# Read the sudoers files of an image on stdin. Fail if a rule lets sudo run with
# no password, or if the wheel group has no rule, because an administrator could
# then not use sudo at all (brussels#290).

set -euo pipefail

awk '
	/^[[:space:]]*#/ { next }
	/NOPASSWD|!authenticate/ { print "sudo rule with no password: " $0; bad = 1 }
	/^[[:space:]]*%wheel[[:space:]]/ { wheel = 1 }
	END {
		if (!wheel) { print "the wheel group has no sudo rule"; bad = 1 }
		exit bad
	}' >&2
