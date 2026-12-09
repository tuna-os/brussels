"""scripts/ownership_export_removals.py: the paths `just export` removes."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "ownership_export_removals", ROOT / "scripts/ownership_export_removals.py")
removals = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(removals)
metadata = removals.metadata


def _record(kind, **extra):
    return {"type": kind, "mode": 0o644, "uid": 0, "gid": 0, "mtime_ns": 0, "xattrs": {}, **extra}


def _sidecar(tmp_path, snapshot):
    entries = [{"path": "/" + path, "component": "c.bst", "producer": "p:c.bst", "interval": "monthly"}
               for path, record in snapshot.items() if record["type"] in ("file", "symlink")]
    data = {"schema": 3, "arch": "amd64", "variant": "default", "basis_sha256": "0" * 64,
            "layer_artifact": "x", "oci_manifest_digest": "sha256:" + "0" * 64,
            "binding": "oci-layout", "snapshot": snapshot,
            "snapshot_sha256": metadata._canonical(snapshot), "entries": entries}
    path = tmp_path / "source.json"
    path.write_text(json.dumps(data))
    return path


def _tree():
    return {
        "usr/share/wayland-sessions": _record("directory"),
        "usr/share/wayland-sessions/gnome.desktop": _record("file", sha256="1" * 64),
        "usr/share/wayland-sessions/xfwl4.desktop": _record("file", sha256="2" * 64),
        "usr/share/wayland-sessions/sub": _record("directory"),
        "usr/share/wayland-sessions/sub/gnome.desktop": _record("file", sha256="3" * 64),
    }


def test_drops_matching_paths_and_keeps_a_valid_sidecar(tmp_path):
    source = _sidecar(tmp_path, _tree())
    output = tmp_path / "out.json"
    removed = removals.drop(source, ["/usr/share/wayland-sessions/gnome*.desktop"], output)
    # A `*` never crosses a `/`, as in the shell `rm` of the export.
    assert removed == ["usr/share/wayland-sessions/gnome.desktop"]
    final = metadata._load_final(output)
    assert "usr/share/wayland-sessions/gnome.desktop" not in final["snapshot"]
    assert "usr/share/wayland-sessions/sub/gnome.desktop" in final["snapshot"]
    paths = {entry["path"] for entry in final["entries"]}
    assert "/usr/share/wayland-sessions/gnome.desktop" not in paths
    metadata._validate_entries(final["entries"], final["snapshot"])


def test_refuses_to_drop_a_directory(tmp_path):
    source = _sidecar(tmp_path, _tree())
    with pytest.raises(ValueError, match="files and symlinks"):
        removals.drop(source, ["/usr/share/wayland-sessions/su*"], tmp_path / "out.json")


def test_refuses_to_drop_a_hardlink_anchor(tmp_path):
    tree = _tree()
    tree["usr/share/wayland-sessions/xfwl4.desktop"]["hardlink"] = "usr/share/wayland-sessions/gnome.desktop"
    source = _sidecar(tmp_path, tree)
    with pytest.raises(ValueError, match="hardlink anchor"):
        removals.drop(source, ["/usr/share/wayland-sessions/gnome*.desktop"], tmp_path / "out.json")


def test_export_recipe_and_sidecar_share_one_removal_list():
    """The RUN and the sidecar both read XFCE_ONLY_REMOVE, so they cannot
    drift: a path the RUN removes but the sidecar keeps fails rebind."""
    recipe = (ROOT / "just/buildstream.just").read_text()
    assert "XFCE_ONLY_REMOVE=(" in recipe
    assert re.search(r'for pattern in "\$\{XFCE_ONLY_REMOVE\[@\]\}"; do REMOVE_ARGS\+=', recipe)
    assert "scripts/ownership_export_removals.py" in recipe
    assert "rebind-exported" in recipe
