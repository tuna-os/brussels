"""brussels-retro: a layer over the base image, with no Windows-derived or third-party artwork (#330)."""

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
THEME = REPO / "elements" / "retro" / "theme.bst"
OLD_NAMES = ("Chicago95", "winblues", "Start")


def _script():
    return yaml.safe_load(THEME.read_text())["config"]["install-commands"][0]


def test_variant_layer_has_no_runtime_dependencies():
    """The compose must hold only the variant's own files, not the base image."""
    layer = yaml.safe_load((REPO / "elements" / "oci" / "layers" / "brussels-retro.bst").read_text())
    assert layer["kind"] == "compose"
    for name in layer["build-depends"]:
        element = yaml.safe_load((REPO / "elements" / name).read_text())
        assert not element.get("depends"), f"{name} would pull its runtime dependencies into the layer"


def test_theme_ships_only_gtk_xfwm4_and_notifyd_themes():
    script = _script()
    # No icon or cursor theme, sound, font, Plymouth theme or wallpaper is copied.
    for unwanted in ("Icons/", "Cursors/", "sounds/", "Plymouth", "Extras/", "Fonts/", "colorschemes"):
        assert unwanted not in script, unwanted
    for removed in (
        "misc",
        "branding_*.png",
        "status_badge_c95.png",
        "hglass_f*.png",
        "Wait.png",
        "throbber",
        "thunar-throbber.css",
    ):
        assert removed in script, removed
    assert "process-working-symbolic" in script
    assert "IconTheme=Adwaita" in script
    assert "CursorTheme=Adwaita" in script
    # The audits that fail the build.
    assert "artwork that must not ship is installed" in script
    assert "removed artwork still present" in script
    assert "CSS still references removed artwork" in script
    assert "index.theme still mentions Windows" in script
    assert "still names itself" in script


def test_theme_installs_under_neutral_name():
    assert '"$themes/Retro"' in _script()


def test_variant_is_built_and_published():
    workflow = (REPO / ".github" / "workflows" / "build-multirunner.yml").read_text()
    assert "VARIANTS: retro" in workflow
    assert 'just export-variant "$v"' in workflow
    assert "brussels-${v}" in workflow
    containerfile = (REPO / "variants" / "retro" / "Containerfile").read_text()
    assert "FROM ${BASE_IMAGE}" in containerfile
    assert "VARIANT_ID=retro" in containerfile


def test_variant_layer_build_follows_base_build():
    """The variant reuses the base build's cache and cannot use up the job first (#315)."""
    workflow = yaml.safe_load((REPO / ".github" / "workflows" / "build-multirunner.yml").read_text())
    steps = workflow["jobs"]["build_final"]["steps"]
    names = [step.get("name") for step in steps]
    base = names.index("Build Final Target")
    assert names.index("Download and Merge CAS Chunks") < base
    assert names.index("Build variant layers") == base + 1
    # The last push comes after both builds, so it can save what each one made.
    assert base + 1 < names.index("Finish the element cache push")
    assert base + 1 < names.index("Check out the artifact and free the CAS")
    variant_build = steps[base + 1]
    assert " 60m just bst" in variant_build["run"]
    assert "mkdir -p logs" in variant_build["run"]
    assert " 210m just bst" in steps[base]["run"]
    assert "mkdir -p logs" in steps[base]["run"]


def test_variant_config_is_declared_in_policy():
    policy = yaml.safe_load((REPO / "tests" / "xfce-policy.yml").read_text())
    shipped = sorted(p.relative_to(REPO).as_posix() for p in (REPO / "files" / "retro").rglob("*.xml"))
    assert shipped
    for path in shipped:
        assert path in policy["config_overrides"], path


def test_shipped_config_uses_neutral_names():
    for path in (REPO / "files" / "retro").rglob("*.xml"):
        text = path.read_text()
        for old in OLD_NAMES:
            assert f'value="{old}' not in text, f"{path}: {old}"
        assert "Hourglass" not in text


def test_theme_license_is_in_the_image():
    """GPL-3.0 section 4: recipients get the license text and the notices."""
    licenses = REPO / "files/retro/usr/share/licenses/brussels-retro"
    assert "Version 3, 29 June 2007" in (licenses / "GPL-3.0.txt").read_text()
    assert "Chicago95" in (licenses / "NOTICE").read_text()  # upstream credit stays
    assert "licenses/brussels-retro/CREDITS" in _script()


def test_thunar_css_edit_keeps_comments_balanced(tmp_path):
    """The throbber import closes a commented-out block; removing it must not leave it open."""
    import subprocess

    line = next(line for line in _script().splitlines() if "gtk-3.0/apps/thunar.css" in line and line.strip().startswith("sed"))
    css = tmp_path / "thunar.css"
    css.write_text(
        '.a { color: red; }\n'
        '/*  You can enable the spin button theme\n'
        '    .thunar menubar > menuitem:last-child {\n  margin: 0;\n}\n'
        '@import url("thunar-throbber.css");*/\n'
        'image { -gtk-icon-source: url("assets/status_badge_c95.png"); }\n'
        '.thunar notebook { color: blue; }\n'
    )
    subprocess.run(["bash", "-c", line.replace('"$t/gtk-3.0/apps/thunar.css"', f'"{css}"')], check=True)
    out = css.read_text()
    assert out.count("/*") == out.count("*/")
    assert "thunar-throbber" not in out and "status_badge_c95" not in out
    assert ".thunar notebook" in out


def test_theme_needs_no_compiler():
    """The theme only copies and edits files, so it must not pull in a toolchain.

    Run 50918509114 compiled the freedesktop-sdk bootstrap from source for this
    layer and timed out before the theme audits (#330).
    """
    theme = yaml.safe_load((REPO / "elements/retro/theme.bst").read_text())
    assert theme["build-depends"] == [
        "freedesktop-sdk.bst:public-stacks/runtime-gnu.bst",
        "freedesktop-sdk.bst:components/grep.bst",
        "freedesktop-sdk.bst:components/sed.bst",
    ]
