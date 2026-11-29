kind: script
description: |
  Brussels OCI image — Wayland desktop with xfwl4 compositor.

build-depends:
  - gnome-build-meta.bst:freedesktop-sdk.bst:components/fakecap.bst
  - gnome-build-meta.bst:freedesktop-sdk.bst:components/oci-builder.bst
  - freedesktop-sdk.bst:components/glib.bst
  - gnome-build-meta.bst:core-deps/dconf.bst
  - gnome-build-meta.bst:freedesktop-sdk.bst:vm/prepare-image.bst
  - oci/layers/xfce-linux-init-scripts.bst
  - filename: gnome-build-meta.bst:oci/gnomeos/image.bst
    config:
      location: /parent
  - filename: oci/layers/xfce-linux.bst
    config:
      location: /layer

environment:
  LD_PRELOAD: /usr/libexec/fakecap/fakecap.so
  FAKECAP_DB: /fakecap

variables:
  sysroot-seed: a1b2c3d4-e5f6-7890-abcd-ef1234567890

config:
  commands:
    - mkdir /fakecap
    - |
      prepare-image.sh \
         --sysroot /layer \
         --initscripts /initial_scripts \
         --seed "%{sysroot-seed}" \
         --noroot --noboot >/dev/null

    - |
      systemd-sysusers --root /layer

    - |
      # Remove the root password for live-style access. The image ships no
      # other account: the installer creates the first user (brussels#342).
      if [ -f /layer/etc/shadow ]; then
        sed -i "s|^root:[^:]*:|root::|" /layer/etc/shadow
      fi

    - |
      # Skip GNOME Initial Setup for new users (use skeleton)
      mkdir -p /layer/etc/skel/.config
      touch /layer/etc/skel/.config/gnome-initial-setup-done

    - |
      # Default to the xfwl4 session (wayland-sessions/xfwl4.desktop)
      if [ -f /layer/etc/gdm/custom.conf ]; then
        sed -i 's/DefaultSession=.*/DefaultSession=xfwl4/' /layer/etc/gdm/custom.conf
      fi

    - |
      # Brussels is XFCE only. The layer carries the GNOME OS files of the
      # parent image, so deleting a file here would leave the parent's copy
      # in place. Delete it from the layer and write an OCI whiteout
      # (.wh.<name>), which hides the parent's copy in the final image.
      # Removed: every GNOME session entry that GDM lists, and the GNOME
      # first-run (gnome-initial-setup, the GNOME OS tour app).
      # Kept: gnome-shell, GDM and gnome-session binaries. GDM's greeter is a
      # gnome-shell in "gdm" mode, and the GNOME OS base needs them (ADR 0001).
      # With no GNOME session entry, no session choice or autologin can start
      # GNOME Shell as a user session.
      whiteout() {
        for f in "$@"; do
          [ -e "$f" ] || [ -L "$f" ] || continue
          d=$(dirname "$f"); b=$(basename "$f")
          rm -f "$f"
          : > "$d/.wh.$b"
        done
      }
      whiteout /layer/usr/share/wayland-sessions/gnome*.desktop \
               /layer/usr/share/xsessions/gnome*.desktop \
               /layer/usr/share/applications/gnome-initial-setup.desktop \
               /layer/usr/share/applications/org.gnome.Tour.desktop \
               /layer/etc/xdg/autostart/gnome-initial-setup*.desktop \
               /layer/usr/share/gnome-session/sessions/gnome-initial-setup.session
      # The image must keep the XFCE session and lose every GNOME one.
      test -f /layer/usr/share/wayland-sessions/xfwl4.desktop
      if ls /layer/usr/share/wayland-sessions/gnome*.desktop /layer/usr/share/xsessions/gnome*.desktop 2>/dev/null; then
        echo "a GNOME session entry is still in the layer" >&2
        exit 1
      fi

    - |
      glib-compile-schemas /layer/usr/share/glib-2.0/schemas

    # bootc images must not have both /etc and /usr/etc.
    - |
      if [ -d /layer/usr/etc ]; then
        mkdir -p /layer/etc
        cp -a /layer/usr/etc/. /layer/etc/
        rm -rf /layer/usr/etc
      fi

    - |
      dconf update /layer/etc/dconf/db

    - |
      cd "%{install-root}"
      build-oci <<EOF
      mode: oci
      gzip: disabled
      images:
      - os: linux
        architecture: "%{go-arch}"
        parent:
          image: /parent
        layer: /layer
        comment: "Import Brussels layer"
        config:
          Labels:
            'com.github.containers.toolbox': 'true'
            'org.opencontainers.image.title': 'Brussels'
            'org.opencontainers.image.description': 'Brussels by TunaOS: experimental Xfce Wayland desktop with xfwl4'
            'org.opencontainers.image.vendor': 'TunaOS'
            'org.opencontainers.image.licenses': 'GPL-3.0'
            'org.opencontainers.image.url': 'https://github.com/tuna-os/brussels'
            'org.opencontainers.image.source': 'https://github.com/tuna-os/brussels'
            'containers.bootc': '1'
        index-annotations:
          'org.opencontainers.image.ref.name': 'ghcr.io/tuna-os/brussels:latest'
      EOF
