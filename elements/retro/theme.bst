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
  terminal color scheme file, and the start-button and Windows logo images.
  The build fails if any file or text of the removed set is present.

  The last upstream tag (v3.0.1) is from June 2022 and lacks 164 later
  fixes, so this pins a master commit (docs/retro.md).

build-depends:
- freedesktop-sdk.bst:public-stacks/buildsystem-make.bst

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
    # The Windows word mark, the flag and "e" badges and the busy animation.
    rm -rf "$t"/gtk-3.0/assets/branding_W95*.png \
           "$t"/gtk-3.0/assets/status_badge_ie.png \
           "$t"/gtk-3.0/assets/status_badge_msw.png \
           "$t"/gtk-3.0/assets/throbber

    # The theme answers to its new name everywhere it names itself.
    grep -rIl 'Chicago95' "$t" | while IFS= read -r f; do sed -i 's/Chicago95/Retro/g' "$f"; done

    # Credit file for the GPL notice (files/retro/usr/share/licenses).
    install -D -m 0644 CREDITS "%{install-root}%{datadir}/licenses/brussels-retro/CREDITS"

    # Audit: no icon or cursor theme, sound, font or boot splash theme.
    if [ -e "%{install-root}%{datadir}/icons" ] || [ -e "%{install-root}%{datadir}/sounds" ] \
       || [ -e "%{install-root}%{datadir}/plymouth" ] || [ -e "%{install-root}%{datadir}/fonts" ]; then
      echo "artwork that must not ship is installed" >&2
      exit 1
    fi
    # Audit: the installed theme no longer calls itself by the upstream name.
    if grep -rIl 'Chicago95' "$t" >&2; then
      echo "the theme still names itself Chicago95" >&2
      exit 1
    fi
