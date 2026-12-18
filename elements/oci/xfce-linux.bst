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
  - filename: oci/layers/xfce-linux.bst
    config:
      location: /layer
  # Chunkah ownership (docs/chunkah-ownership.md). Neither one enters the
  # image: the sidecar goes next to the OCI layout, in .dakota/.
  - filename: oci/chunkah/xfce-linux.bst
    config:
      location: /ownership
  - filename: oci/chunkah-metadata-tool.bst
    config:
      location: /ownership-tool

environment:
  LD_PRELOAD: /usr/libexec/fakecap/fakecap.so
  FAKECAP_DB: /fakecap

variables:
  sysroot-seed: a1b2c3d4-e5f6-7890-abcd-ef1234567890

config:
  commands:
    - mkdir /fakecap
    # The ownership basis must describe the staged layer exactly, before
    # the commands below change it.
    - |
      python3 /ownership-tool/ownership-tool/ownership_metadata.py verify-basis \
        --root /layer --basis /ownership/ownership/basis.json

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
      # Brussels composes its own single layer (no gnomeos parent image),
      # so the layer carries no GNOME session. It must carry the XFCE one.
      test -f /layer/usr/share/wayland-sessions/xfwl4.desktop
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
      # The image's name, description and vendor come from tunaos.toml,
      # through the branding the layer carries (xfce-linux/branding.bst).
      for env in /layer/usr/share/*/sibling-branding.env; do . "$env"; done
      test -n "${SIBLING_NAME:-}"
      cd "%{install-root}"
      build-oci <<EOF
      mode: oci
      gzip: disabled
      images:
      - os: linux
        architecture: "%{go-arch}"
        layer: /layer
        comment: "Import ${SIBLING_NAME} layer"
        config:
          Labels:
            'com.github.containers.toolbox': 'true'
            'org.opencontainers.image.title': '${SIBLING_NAME}'
            'org.opencontainers.image.description': '${SIBLING_DESCRIPTION}'
            'org.opencontainers.image.vendor': '${TUNAOS_PROJECT_NAME}'
            'org.opencontainers.image.licenses': 'GPL-3.0'
            'org.opencontainers.image.url': 'https://github.com/tuna-os/brussels'
            'org.opencontainers.image.source': 'https://github.com/tuna-os/brussels'
            'containers.bootc': '1'
        index-annotations:
          'org.opencontainers.image.ref.name': '${SIBLING_IMAGE}:latest'
      EOF

    # build-oci normalizes generated metadata, so bind ownership to the
    # finished archive (the single layer), not to /layer.
    # The sidecar path is the one Dakota uses; `just export` reads it.
    - |
      python3 /ownership-tool/ownership-tool/ownership_metadata.py finalize-oci \
        --layout "%{install-root}" --root /layer \
        --basis /ownership/ownership/basis.json \
        --arch "%{go-arch}" --variant default \
        --output /ownership/final.json
      mkdir -p "%{install-root}/.dakota"
      cp /ownership/final.json "%{install-root}/.dakota/ownership-final.json"
