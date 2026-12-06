# Override of gnome-build-meta's core-deps/osinfo-db-tools.bst (junction ref
# 50.4). releases.pagure.org now answers 404 for this tarball, so a build
# with no cached artifact stops in fetch (tuna-os/brussels run 47633542566).
# libosinfo publishes the same file as a GitLab release asset: the sha256
# below is the junction's ref, and the GitLab file has the same digest.
# The rest is the gnome-50 element as is. Drop this file and its override in
# gnome-build-meta.bst when the junction stops using releases.pagure.org.
kind: meson
sources:
- kind: tar
  url: gitlab_files:api/v4/projects/libosinfo%2Fosinfo-db-tools/packages/generic/release-assets/v1.12.0/osinfo-db-tools-1.12.0.tar.xz
  ref: f3315f675d18770f25dea8ed04b20b8fc80efb00f60c37ee5e815f9c3776e7f3
build-depends:
- freedesktop-sdk.bst:components/libxslt.bst
- freedesktop-sdk.bst:components/perl-xml-parser.bst
- freedesktop-sdk.bst:public-stacks/buildsystem-meson.bst
depends:
- gnome-build-meta.bst:sdk/glib.bst
- gnome-build-meta.bst:sdk/json-glib.bst
- gnome-build-meta.bst:sdk/libsoup.bst
- freedesktop-sdk.bst:components/libarchive.bst
- freedesktop-sdk.bst:components/libxml2.bst
- freedesktop-sdk.bst:public-stacks/runtime-minimal.bst
variables:
  local_flags: >-
    -Wno-error=incompatible-pointer-types
