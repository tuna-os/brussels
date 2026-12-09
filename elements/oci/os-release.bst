kind: manual
description: >-
  Brussels' os-release. The branding keys (NAME, PRETTY_NAME, ID, VARIANT, the
  URLs, LOGO, ANSI_COLOR, CPE_NAME, DEFAULT_HOSTNAME) are tunaos.toml's,
  rendered by scripts/render-branding.sh into files/branding/generated/.
  This element adds only the technical keys. oci/layers/xfce-linux-stack.bst
  lists it after the gnomeos stack, so it replaces GNOME OS's os-release
  ("GNOME OS 50 (Container Image)", ID=org.gnome.os) in the image layer.

# runtime-minimal has no shell on freedesktop-sdk 26.08; see core/sandbox-tools.bst.
build-depends:
  - core/sandbox-tools.bst

depends:
  - freedesktop-sdk.bst:public-stacks/runtime-minimal.bst

sources:
  - kind: local
    path: files/branding/generated/os-release
  - kind: local
    path: files/branding/generated/branding.env

variables:
  strip-binaries: ""

config:
  install-commands:
    - |
      . ./branding.env
      install -d "%{install-root}/usr/lib" "%{install-root}/etc"
      {
        cat os-release
        # The base, as Ohio (also on GNOME OS) declares it.
        echo 'ID_LIKE=org.gnome.os'
        # `just export` replaces both with the build date.
        echo 'VERSION_ID="0"'
        echo 'IMAGE_VERSION="0"'
        echo "IMAGE_ID=\"${SIBLING_ID}\""
        echo "IMAGE_NAME=\"${SIBLING_ID}\""
        echo "IMAGE_VENDOR=\"${SIBLING_IMAGE_VENDOR}\""
        echo "IMAGE_REF=\"ostree-image-signed:docker://${SIBLING_IMAGE}\""
        echo 'IMAGE_FLAVOR="main"'
      } >"%{install-root}/usr/lib/os-release"
      ln -sf ../usr/lib/os-release "%{install-root}/etc/os-release"

public:
  bst:
    split-rules:
      runtime:
        (>):
          - /usr/lib/os-release
          - /etc/os-release
