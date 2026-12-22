# The OS services, tools, firmware and fonts that do not need GNOME Shell.
#
# This is gnome-build-meta's gnomeos-deps/deps.bst, which the image used
# before, without the Shell side: no meta-gnome-core-shell or sdk-platform, no
# GNOME portal, MIME and Plymouth parts, and no sysupdate or pcrlock
# configuration (bootc updates this image). Compare the two when the
# gnome-build-meta junction moves.
kind: stack
description: |
  OS services, tools, firmware and fonts of the image, without GNOME Shell.

depends:
  # ── Base userland: findutils, gawk, tar, locales, fonts, codecs ──
  - freedesktop-sdk.bst:platform.bst
  - freedesktop-sdk.bst:bootstrap/diffutils.bst
  - freedesktop-sdk.bst:bootstrap/findutils.bst
  - freedesktop-sdk.bst:components/tar.bst
  - freedesktop-sdk.bst:components/gawk.bst
  - freedesktop-sdk.bst:components/which.bst
  - freedesktop-sdk.bst:components/procps.bst
  - freedesktop-sdk.bst:components/bash-completion.bst
  - freedesktop-sdk.bst:components/bash-config.bst
  - freedesktop-sdk.bst:components/jq.bst
  - freedesktop-sdk.bst:components/less.bst
  - freedesktop-sdk.bst:components/man-db.bst
  - freedesktop-sdk.bst:components/nano.bst
  - freedesktop-sdk.bst:components/rsync.bst
  - freedesktop-sdk.bst:components/vim.bst
  - gnome-build-meta.bst:gnomeos-deps/nano-default-editor.bst
  - gnome-build-meta.bst:gnomeos-deps/noto-cjk.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/fish.bst

  # ── systemd, tmpfiles and kernel configuration ──
  - freedesktop-sdk.bst:components/openssh-systemd.bst
  - gnome-build-meta.bst:core-deps/systemd-hwdb.bst
  - gnome-build-meta.bst:gnomeos-deps/debuginfod-config.bst
  - gnome-build-meta.bst:gnomeos-deps/journald-config.bst
  - gnome-build-meta.bst:gnomeos-deps/ld-config.bst
  - gnome-build-meta.bst:gnomeos-deps/modprobe-config.bst
  - gnome-build-meta.bst:gnomeos-deps/ntsync.bst
  - gnome-build-meta.bst:gnomeos-deps/uresourced.bst
  - gnome-build-meta.bst:gnomeos-deps/zswap-generator.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/zram-generator.bst

  # ── Network ──
  - core/dnsmasq.bst
  - freedesktop-sdk.bst:components/iproute2.bst
  - freedesktop-sdk.bst:components/iputils.bst
  - freedesktop-sdk.bst:components/nftables.bst
  - freedesktop-sdk.bst:components/wireless-regdb-bin.bst
  - gnome-build-meta.bst:gnomeos-deps/NetworkManager-openconnect.bst
  - gnome-build-meta.bst:gnomeos-deps/NetworkManager-openvpn.bst
  - gnome-build-meta.bst:gnomeos-deps/NetworkManager-vpnc.bst
  - gnome-build-meta.bst:gnomeos-deps/firewalld.bst
  - gnome-build-meta.bst:gnomeos-deps/nm-connectivity-config.bst
  - gnome-build-meta.bst:gnomeos-deps/wpa-supplicant-config.bst
  - gnome-build-meta.bst:gnomeos-deps/wsdd.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/nss-mdns.bst

  # ── Storage and files ──
  - freedesktop-sdk.bst:components/btrfs-progs.bst
  - freedesktop-sdk.bst:components/dosfstools.bst
  - freedesktop-sdk.bst:components/open-iscsi.bst
  - gnome-build-meta.bst:core-deps/udisks2.bst
  - gnome-build-meta.bst:core/baobab.bst
  # Brings gnome-settings-daemon with it. Its units start only from gnome-session.
  - gnome-build-meta.bst:core/gnome-disk-utility.bst
  - gnome-build-meta.bst:core/gvfs-daemon.bst
  - gnome-build-meta.bst:gnomeos-deps/bindfs.bst
  - gnome-build-meta.bst:gnomeos-deps/disable-iscsi.bst
  - gnome-build-meta.bst:gnomeos-deps/udev-hide-usr.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/nvme-cli.bst

  # ── Hardware ──
  - freedesktop-sdk.bst:components/ccid.bst
  - freedesktop-sdk.bst:components/sof-firmware.bst
  - freedesktop-sdk.bst:components/steam-devices.bst
  - freedesktop-sdk.bst:components/usbutils.bst
  - gnome-build-meta.bst:core-deps/boltd.bst
  - gnome-build-meta.bst:core-deps/colord.bst
  - gnome-build-meta.bst:core-deps/power-profiles-daemon.bst
  - gnome-build-meta.bst:gnomeos-deps/alsa-ucm-conf.bst
  - gnome-build-meta.bst:gnomeos-deps/fprintd.bst
  - gnome-build-meta.bst:gnomeos-deps/hidraw-udev.bst
  - gnome-build-meta.bst:gnomeos-deps/iio-sensor-proxy.bst
  - gnome-build-meta.bst:gnomeos-deps/noise-suppression-for-voice.bst
  - gnome-build-meta.bst:gnomeos-deps/pam-pkcs11.bst
  - gnome-build-meta.bst:gnomeos-deps/switcheroo-control.bst
  - gnome-build-meta.bst:gnomeos-deps/uinput.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/android-udev-rules.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/mokutil.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/opensc.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/spice-vdagent.bst

  # ── Printing ──
  - freedesktop-sdk.bst:components/cups-daemon.bst
  - gnome-build-meta.bst:core-deps/cups-pk-helper.bst
  - gnome-build-meta.bst:core-deps/system-config-printer.bst

  # ── Desktop services: secrets, location, user folders, icons, dialogs ──
  - freedesktop-sdk.bst:components/desktop-file-utils.bst
  - freedesktop-sdk.bst:components/geoclue.bst
  - freedesktop-sdk.bst:components/xdg-user-dirs.bst
  - gnome-build-meta.bst:core-deps/oo7-daemon.bst
  - gnome-build-meta.bst:core-deps/oo7-pam.bst
  - gnome-build-meta.bst:core-deps/oo7-portal.bst
  - gnome-build-meta.bst:gnomeos-deps/oo7-cli.bst
  - gnome-build-meta.bst:sdk/adwaita-fonts.bst
  - gnome-build-meta.bst:sdk/adwaita-icon-theme.bst
  - gnome-build-meta.bst:void/zenity.bst

  # ── Input methods ──
  - gnome-build-meta.bst:core-deps/ibus-daemon.bst
  - gnome-build-meta.bst:gnomeos-deps/ibus-anthy.bst
  - gnome-build-meta.bst:gnomeos-deps/ibus-hangul.bst
  - gnome-build-meta.bst:gnomeos-deps/ibus-libpinyin.bst

  # ── Apps and containers ──
  - gnome-build-meta.bst:gnomeos-deps/flathub-config.bst
  - gnome-build-meta.bst:gnomeos-deps/sysext-utils.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/distrobox.bst
  - gnome-build-meta.bst:freedesktop-sdk-extra.bst:components/toolbox.bst

(?):
- arch == "x86_64":
    depends:
      (>):
      - gnome-build-meta.bst:gnomeos-deps/thermald.bst
