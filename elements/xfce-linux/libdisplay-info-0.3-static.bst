kind: meson
description: |
  libdisplay-info 0.3.0 as a static library, for xfwl4 only.

  xfwl4 4.21.1 locks the libdisplay-info-sys 0.3.0 crate. Its build script
  asks pkg-config for libdisplay-info `>= 0.1.0, < 0.4.0`. Both junctions
  ship 0.4.0 (freedesktop-sdk 26.08, gnome-build-meta 51), so xfwl4 links
  this copy statically. It installs to its own prefix and is a build
  dependency of xfwl4 only, so it never reaches the image and does not
  overlap with gnome-build-meta's 0.4.0.

  Drop this element when xfwl4 accepts libdisplay-info 0.4. xfwl4's main
  branch still locks the 0.3.0 crate (checked 2026-12-05).

build-depends:
- freedesktop-sdk.bst:public-stacks/buildsystem-meson.bst
- freedesktop-sdk.bst:components/hwdata.bst

variables:
  prefix: /usr/lib/xfwl4/libdisplay-info-0.3
  lib: lib
  meson-local: -Ddefault_library=static

sources:
- kind: git_repo
  url: freedesktop:emersion/libdisplay-info.git
  track: 0.3.*
  ref: 0.3.0-0-g47a5590e9c4eb35d67651b8c05a55f1a48259329
