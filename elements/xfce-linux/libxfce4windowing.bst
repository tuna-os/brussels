kind: meson
description: |
  Windowing environment abstraction library for XFCE (tuna-os/xfce-linux#158).

build-depends:
# meson.build: find_program('python3', required: true)
- freedesktop-sdk.bst:components/python3.bst
- freedesktop-sdk.bst:public-stacks/buildsystem-meson.bst
- freedesktop-sdk.bst:components/gobject-introspection.bst
- freedesktop-sdk.bst:components/vala.bst
- freedesktop-sdk.bst:components/gettext.bst
- freedesktop-sdk.bst:components/wayland-protocols.bst
- freedesktop-sdk.bst:components/wayland.bst
- xfce-linux/xfce4-dev-tools.bst

depends:
- freedesktop-sdk.bst:public-stacks/runtime-minimal.bst
- freedesktop-sdk.bst:components/gtk3.bst
- freedesktop-sdk.bst:components/glib.bst
- freedesktop-sdk.bst:components/wayland.bst
- gnome-build-meta.bst:core-deps/libdisplay-info.bst
- freedesktop-sdk.bst:components/xorg-lib-x11.bst
- freedesktop-sdk.bst:components/xorg-lib-xrandr.bst
- xfce-linux/libxfce4util.bst

sources:
- kind: git_repo
  url: xfce:xfce/libxfce4windowing.git
  track: libxfce4windowing-*
  ref: libxfce4windowing-4.21.0-0-gdae198e1dbf766f1c0de943724faaee65b207333
# git_repo does not fetch submodules; the meson build reads these protocol XMLs.
- kind: git_module
  url: freedesktop:wlroots/wlr-protocols.git
  path: protocols/wlr-protocols
  ref: 4264185db3b7e961e7f157e1cc4fd0ab75137568
- kind: git_module
  url: xfce:xfce/xfce-wayland-protocols.git
  path: protocols/xfce-wayland-protocols
  ref: c3fdcd6711c114733f3589ac92661f225a62c3d8
