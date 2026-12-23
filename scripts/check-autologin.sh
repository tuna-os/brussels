#!/usr/bin/bash
# scripts/check-autologin.sh
# Usage: check-autologin.sh <image root>
# Fail if the image logs a user in without a password: greetd (the display
# manager it ships), GDM, a getty, or a member of nopasswdlogin (brussels#290).
# Exit 2 if a file that every image has is missing: the root was not read.

set -euo pipefail

root=${1:?usage: check-autologin.sh <image root>}
for file in etc/greetd/config.toml etc/group usr/lib/systemd/system/getty@.service; do
	[ -r "$root/$file" ] || { echo "no $file: this is not the root of the image" >&2; exit 2; }
done

files=("$root/etc/group" "$root"/etc/greetd/*.toml)
[ ! -e "$root/etc/gdm/custom.conf" ] || files+=("$root/etc/gdm/custom.conf")
units=()
for dir in "$root/etc/systemd/system" "$root/usr/lib/systemd/system"; do
	[ ! -d "$dir" ] || units+=("$dir")
done
# Regular files only: a unit symlink can point outside the root.
mapfile -t gettys < <(grep -rl agetty "${units[@]}")

awk -v root="$root/" '
	function fail() {
		print "login without a password: " substr(FILENAME, length(root) + 1) ": " $0
		bad = 1
	}
	FNR == 1 { section = "" }
	/^[[:space:]]*[#;]/ { next }
	/^[[:space:]]*\[/ { section = $0 }
	FILENAME ~ /\/etc\/group$/ {
		if ($0 ~ /^nopasswdlogin:[^:]*:[^:]*:./) fail()
		next
	}
	FILENAME ~ /\/etc\/greetd\/[^\/]*$/ {
		# initial_session starts with no greeter; so does a default_session
		# that runs as another user than the greeter.
		if ($0 ~ /initial_session/) fail()
		else if (section ~ /default_session/ && $0 ~ /^[[:space:]]*user[[:space:]]*=/ &&
			$0 !~ /=[[:space:]]*["\047]greeter["\047][[:space:]]*(#.*)?$/) fail()
		next
	}
	FILENAME ~ /\/etc\/gdm\/[^\/]*$/ {
		if (tolower($0) ~ /^[[:space:]]*(automatic|timed)loginenable[[:space:]]*=[[:space:]]*(true|1)/) fail()
		next
	}
	/agetty.*[[:space:]](--autologin|-a)/ { fail() }
	END { exit bad }
' "${files[@]}" "${gettys[@]}" >&2
