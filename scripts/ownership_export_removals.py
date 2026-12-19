#!/usr/bin/env python3
"""Drop the paths that `just export` removes from an ownership sidecar.

Brussels removes the GNOME session entries and the GNOME first-run while it
squashes the image (just/buildstream.just). The files come from the gnomeos
parent image, so the BuildStream layer cannot remove them. The OCI-bound
sidecar from oci/xfce-linux.bst still lists them, and Dakota's
`ownership_metadata.py rebind-exported` refuses any path that the export
changes. This script writes a copy of the sidecar without those paths.
`rebind-exported` then checks the exported root against the copy as usual.

This is Brussels-only. ownership_metadata.py stays a verbatim copy of
Dakota's file; this script only uses its loader and canonical digest.
"""
from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import sys
from pathlib import Path, PurePosixPath

_SPEC = importlib.util.spec_from_file_location(
    "ownership_metadata", Path(__file__).resolve().with_name("ownership_metadata.py"))
assert _SPEC is not None and _SPEC.loader is not None
metadata = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(metadata)


def _matches(path: str, patterns: list[str]) -> bool:
    """Match like the shell: a `*` never crosses a `/`."""
    candidate = PurePosixPath(path)
    for pattern in patterns:
        wanted = PurePosixPath(metadata._relative(pattern))
        if candidate.parent == wanted.parent and fnmatch.fnmatchcase(candidate.name, wanted.name):
            return True
    return False


def drop(sidecar: Path, patterns: list[str], output: Path) -> list[str]:
    final = metadata._load_final(sidecar)
    if final["binding"] != "oci-layout":
        metadata._fail("source metadata is not bound to an OCI layout")
    snapshot = final["snapshot"]
    removed = sorted(path for path in snapshot if _matches(path, patterns))
    for path in removed:
        if snapshot[path]["type"] not in ("file", "symlink"):
            metadata._fail(f"export may only remove files and symlinks: /{path}")
    gone = set(removed)
    # A hardlink alias keeps its inode when another alias goes away, but its
    # anchor changes. Refuse that case rather than guess the new anchor.
    linked = sorted(path for path, record in snapshot.items()
                    if path not in gone and record.get("hardlink") in gone)
    if linked:
        metadata._fail(f"export removes a hardlink anchor (first: {linked[:5]})")
    kept = {path: record for path, record in snapshot.items() if path not in gone}
    result = dict(final)
    result["snapshot"] = kept
    result["snapshot_sha256"] = metadata._canonical(kept)
    result["entries"] = [entry for entry in final["entries"]
                         if metadata._relative(entry.get("path")) not in gone]
    result["export_removals"] = ["/" + path for path in removed]
    metadata._write_json(output, result)
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sidecar", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--remove", action="append", default=[], required=True,
                        help="absolute path; shell glob in the last component")
    args = parser.parse_args()
    try:
        removed = drop(args.sidecar, args.remove, args.output)
    except (OSError, ValueError) as error:
        print(f"ownership export removals: {error}", file=sys.stderr)
        return 1
    print(f"ownership export removals: {len(removed)} paths")
    for path in removed:
        print(f"  /{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
