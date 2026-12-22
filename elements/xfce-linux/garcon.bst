kind: meson
description: |
  Freedesktop.org compliant menu library for XFCE (tuna-os/xfce-linux#158).

build-depends:
- freedesktop-sdk.bst:public-stacks/buildsystem-meson.bst
- freedesktop-sdk.bst:components/gobject-introspection.bst
- freedesktop-sdk.bst:components/gettext.bst
- xfce-linux/xfce4-dev-tools.bst

depends:
- freedesktop-sdk.bst:public-stacks/runtime-minimal.bst
- freedesktop-sdk.bst:components/gtk3.bst
- freedesktop-sdk.bst:components/glib.bst
- xfce-linux/libxfce4util.bst
- xfce-linux/libxfce4ui.bst

sources:
- kind: git_repo
  url: xfce:xfce/garcon.git
  track: garcon-4.21.*
  ref: garcon-4.21.1-0-g9e4610bb03a07bcd31ecaf0c30571c6c3a22d136
