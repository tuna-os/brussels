kind: manual
description: |
  The GTK, xfwm4 and notification themes of the brussels-retro variant,
  installed under the neutral name "Retro". They are built from the
  upstream source tree of the Chicago95 project by grassmunk and its
  contributors (github.com/grassmunk/Chicago95, GPL-3.0+/MIT); that credit
  stays in /usr/share/licenses/brussels-retro. See docs/retro.md.

  Not installed, on purpose (issue #330): the Chicago95 icon theme and
  cursor themes (artwork that follows Windows 95 and carries third-party
  marks; the image keeps the base icon and cursor themes), the sound theme
  and startup sound, the Plymouth theme, the wallpapers, the fonts, the
  terminal color scheme file, the start-button, sidebar wordmark, status
  badge and Windows logo images, and the Windows 95 hourglass spinner
  frames (replaced with the icon theme's symbolic spinner). Theme
  metadata points icon and cursor defaults to Adwaita.
  The build fails if any file or text of the removed set is present.

  The last upstream tag (v3.0.1) is from June 2022 and lacks 164 later
  fixes, so this pins a master commit (docs/retro.md).

build-depends:
- freedesktop-sdk.bst:public-stacks/runtime-gnu.bst
- freedesktop-sdk.bst:components/grep.bst
- freedesktop-sdk.bst:components/sed.bst

sources:
- kind: git_repo
  url: github:grassmunk/Chicago95.git
  track: master
  ref: v3.0.1-164-g5da19b8b1e2a886ebf6628403023d5fac3acc3ee

variables:
  strip-binaries: ""

config:
  install-commands:
  - |
    set -eu
    themes="%{install-root}%{datadir}/themes"
    mkdir -p "$themes"

    # GTK 2/3/4, xfwm4 (read by xfwl4) and xfce4-notifyd themes only. The
    # other desktops' themes and misc/ (start-button and Windows logo
    # images) stay out.
    cp -a Theme/Chicago95 "$themes/Retro"
    t="$themes/Retro"
    for d in gnome-shell cinnamon metacity-1 openbox-3 misc; do
      rm -rf "$t/$d"
    done
    # The sidebar word marks, status badges (flag, "e", C95), Windows 95
    # hourglass frames and busy animation.
    rm -rf "$t"/gtk-3.0/assets/branding_*.png \
           "$t"/gtk-3.0/assets/status_badge_c95.png \
           "$t"/gtk-3.0/assets/status_badge_ie.png \
           "$t"/gtk-3.0/assets/status_badge_msw.png \
           "$t"/gtk-3.0/assets/hglass_f*.png \
           "$t"/gtk-3.0/assets/Wait.png \
           "$t"/gtk-3.0/assets/throbber \
           "$t"/gtk-3.0/apps/thunar-throbber.css

    # Drop CSS references to the removed sidebar/badge/throbber assets.
    sed -i -e '/branding_/d' -e 's/margin-left: 18px;/margin-left: 0;/' "$t/gtk-3.0/apps/whiskermenu.css"
    sed -i -e '/branding_/d' "$t/gtk-3.0/apps/mate.css"
    # The throbber @import closes a commented-out block (`...css");*/`), so keep
    # the `*/` and only drop the import itself.
    sed -i -e '/status_badge_c95/d' -e 's|@import url("thunar-throbber\.css");\*/|*/|' -e '/thunar-throbber\.css/d' "$t/gtk-3.0/apps/thunar.css"

    # Replace the Windows 95 hourglass spinner in GTK 3 and GTK 4 with the
    # standard icon-theme symbolic spinner.
    sed -i '/^\/\* Spinner \*\/$/,$d' "$t/gtk-3.0/gtk-widgets.css"
    cat >> "$t/gtk-3.0/gtk-widgets.css" <<'EOF'
    @keyframes retro-spin {
      to { -gtk-icon-transform: rotate(1turn); }
    }

    spinner {
      min-width: 24px;
      min-height: 24px;
      background: none;
      opacity: 0;
      -gtk-icon-source: -gtk-icontheme('process-working-symbolic'); }
      spinner:backdrop {
        color: @bg_color; }
      spinner:checked {
        opacity: 1;
        animation: retro-spin 1s linear infinite; }
      spinner:checked:disabled {
        opacity: 0.5;
        -gtk-icon-shadow: none; }
    EOF

    sed -i '/^\/\* The Windows 95 hourglass/,$d' "$t/gtk-4.0/gtk-widgets.css"
    cat >> "$t/gtk-4.0/gtk-widgets.css" <<'EOF'
    @keyframes retro-spin {
      to { -gtk-icon-transform: rotate(1turn); }
    }

    spinner {
      min-width: 24px;
      min-height: 24px;
      padding: 0;
      margin: 0;
      border: none;
      border-radius: 0;
      box-shadow: none;
      background: none;
      background-color: transparent;
      background-image: none;
      opacity: 0;
      color: @fg_color;
      -gtk-icon-shadow: none;
      -gtk-icon-source: -gtk-icontheme('process-working-symbolic'); }
      spinner:checked {
        opacity: 1;
        animation: retro-spin 1s linear infinite; }
      spinner:backdrop {
        color: @bg_color; }
      spinner:checked:disabled {
        opacity: 0.5;
        -gtk-icon-shadow: none; }
    EOF

    # The theme answers to its new name everywhere it names itself.
    grep -rIl 'Chicago95' "$t" | while IFS= read -r f; do sed -i 's/Chicago95/Retro/g' "$f"; done

    # Neutral theme metadata pointing icon and cursor defaults to Adwaita.
    cat > "$t/index.theme" <<'EOF'
    [Desktop Entry]
    Encoding=UTF-8
    Name=Retro
    Type=X-GNOME-Metatheme
    Comment=Classic gray-bevel GTK, xfwm4, and notification theme.

    [X-GNOME-Metatheme]
    GtkTheme=Retro
    IconTheme=Adwaita
    CursorTheme=Adwaita
    CursorSize=32
    EOF

    # Credit file for the GPL notice (files/retro/usr/share/licenses).
    install -D -m 0644 CREDITS "%{install-root}%{datadir}/licenses/brussels-retro/CREDITS"

    # Audit: no icon or cursor theme, sound, font or boot splash theme.
    if [ -e "%{install-root}%{datadir}/icons" ] || [ -e "%{install-root}%{datadir}/sounds" ] \
       || [ -e "%{install-root}%{datadir}/plymouth" ] || [ -e "%{install-root}%{datadir}/fonts" ]; then
      echo "artwork that must not ship is installed" >&2
      exit 1
    fi
    # Audit: no removed branding, hourglass, throbber or badge artwork remains.
    for p in "$t"/gtk-3.0/assets/branding_*.png \
             "$t"/gtk-3.0/assets/hglass_f*.png \
             "$t"/gtk-3.0/assets/Wait.png \
             "$t"/gtk-3.0/assets/status_badge_c95.png \
             "$t"/gtk-3.0/assets/status_badge_ie.png \
             "$t"/gtk-3.0/assets/status_badge_msw.png \
             "$t"/gtk-3.0/assets/throbber \
             "$t"/gtk-3.0/apps/thunar-throbber.css; do
      if [ -e "$p" ]; then
        echo "removed artwork still present: $p" >&2
        exit 1
      fi
    done
    if grep -rE 'url\([^)]*(branding_|hglass_|throbber|status_badge_(c95|ie|msw))' "$t" >&2; then
      echo "CSS still references removed artwork" >&2
      exit 1
    fi
    if grep -qi 'windows' "$t/index.theme" >&2; then
      echo "index.theme still mentions Windows" >&2
      exit 1
    fi
    if ! grep -q '^IconTheme=Adwaita$' "$t/index.theme" || ! grep -q '^CursorTheme=Adwaita$' "$t/index.theme"; then
      echo "index.theme does not point to Adwaita icon/cursor defaults" >&2
      exit 1
    fi
    # Audit: the installed theme no longer calls itself by the upstream name.
    if grep -rIl 'Chicago95' "$t" >&2; then
      echo "the theme still names itself Chicago95" >&2
      exit 1
    fi
