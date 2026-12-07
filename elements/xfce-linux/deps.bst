# XFCE Linux dependencies stack
#
# Pulls in freedesktop-sdk base plus all dependencies needed for the
# XFCE desktop stack, xfwl4 compositor, and supporting applications.

kind: stack
description: |
  XFCE Linux desktop stack dependencies and applications.

depends:
  # gnome-build-meta base (provides freedesktop-sdk infrastructure)
  - gnome-build-meta.bst:gnomeos-deps/deps.bst

  # ── XFCE Desktop Stack (from our monorepo) ─────────────
  - xfce-linux/xfce-linux-cluster.bst

  # ── XFCE Opinionated Experience Layer (Aurora equivalent, xfce-linux#40) ─
  - xfce-linux/experience-layer.bst

  # ── XFCE Session Configuration & Branding ──────────────
  - xfce-linux/session-config.bst
  # TunaOS fastfetch branding (/etc/xdg/fastfetch/config.jsonc + lettermark)
  - xfce-linux/fastfetch-branding.bst
  # XFCE-logo Plymouth splash (shadows the parent layer's GNOME watermark)
  - xfce-linux/plymouth-theme.bst

  # ── Accessibility ──────────────────────────────────────
  # Screen reader (/usr/bin/orca); named here so it stays in the image
  - gnome-build-meta.bst:core/orca.bst

  # ── freedesktop-sdk utilities ──────────────────────────
  - freedesktop-sdk.bst:components/buildstream2.bst
  - freedesktop-sdk.bst:components/debuginfod.bst
  - freedesktop-sdk.bst:components/git.bst
  - freedesktop-sdk.bst:components/git-lfs.bst
  - freedesktop-sdk.bst:components/podman.bst
  - freedesktop-sdk.bst:components/skopeo.bst
  - freedesktop-sdk.bst:components/containers-common.bst

  # ── System tools ───────────────────────────────────────
  - xfce-linux/fastfetch.bst
  - freedesktop-sdk.bst:components/bpf-maybe.bst
  - freedesktop-sdk.bst:components/vmlinuxh.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/just.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/wl-clipboard.bst
  - freedesktop-sdk.bst:components/libseat.bst
  - gnome-build-meta.bst:core-deps/libdisplay-info.bst
