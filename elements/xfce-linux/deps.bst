# XFCE Linux dependencies stack
#
# Pulls in freedesktop-sdk base plus all dependencies needed for the
# XFCE desktop stack, xfwl4 compositor, and supporting applications.

kind: stack
description: |
  XFCE Linux desktop stack dependencies and applications.

depends:
  # ── Hand-picked OS services (structure follows projectbluefin/dakota) ──
  # No GNOME Shell, mutter, GDM, gnome-session or sdk-platform.
  - gnome-build-meta.bst:gnomeos/initramfs/signed-modules.bst
  - gnome-build-meta.bst:oci/initramfs/image.bst
  - freedesktop-sdk.bst:components/linux-firmware.bst
  - freedesktop-sdk.bst:components/systemd.bst
  - gnomeos-deps/bootc.bst
  # bootc/OS plumbing that oci/gnomeos/stack.bst used to supply
  - gnome-build-meta.bst:oci/integration/bootc-config.bst
  - gnome-build-meta.bst:core/systemd-presets.bst
  - gnome-build-meta.bst:gnomeos-deps/preset-all.bst
  - freedesktop-sdk.bst:vm/config/useradd-ostree.bst
  - freedesktop-sdk.bst:vm/config/sudo.bst
  - gnome-build-meta.bst:oci/integration/lvm2-enable-activation.bst
  - gnome-build-meta.bst:core-deps/plymouth.bst
  - gnome-build-meta.bst:core-deps/NetworkManager.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/accountsservice.bst
  - gnome-build-meta.bst:core-deps/upower.bst
  - freedesktop-sdk.bst:components/polkit.bst
  - freedesktop-sdk.bst:components/pipewire-daemon.bst
  - freedesktop-sdk.bst:components/wireplumber.bst
  - freedesktop-sdk.bst:components/xdg-desktop-portal.bst
  - gnome-build-meta.bst:core-deps/xdg-desktop-portal-gtk.bst
  # fwupd itself; NOT gnomeos/fwupd-efi-signed (needs boot-keys/VENDOR.key)
  - gnome-build-meta.bst:core-deps/fwupd.bst
  - freedesktop-sdk.bst:components/openssh.bst
  - freedesktop-sdk.bst:components/flatpak.bst
  # Resolves to core/mesa-default.bst, or aurora/mesa-default.bst under aurora
  # (elements/freedesktop-sdk.bst).
  - freedesktop-sdk.bst:vm/mesa-default.bst

  - xfce-linux/os-services.bst

  # ── Login: greetd + regreet hosted by weston's kiosk shell ─
  - xfce-linux/greetd.bst
  - xfce-linux/regreet.bst
  - freedesktop-sdk.bst:components/weston.bst

  # ── XFCE Desktop Stack (from our monorepo) ─────────────
  - xfce-linux/xfce-linux-cluster.bst

  # ── XFCE Opinionated Experience Layer (Aurora equivalent, xfce-linux#40) ─
  - xfce-linux/experience-layer.bst

  # ── XFCE Session Configuration & Branding ──────────────
  - xfce-linux/session-config.bst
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

# Apple Silicon: firmware handoff and the Stage 2 boot chain.
(?):
- aurora == true:
    depends:
      (>):
      - aurora/system.bst
