kind: junction

# Refs, options and the patch queue match projectbluefin/dakota, so that
# junction elements get Dakota's cache keys and come from
# cache.projectbluefin.io (tuna-os/bst-ci#142). Follow Dakota's pins.
sources:
- kind: git_repo
  url: gnome:gnome-build-meta.git
  track: gnome-51
  ref: 51.1-36-g8a89846df11e86cee57c728a86a247e61d604b84
- kind: patch_queue
  path: patches/gnome-build-meta

config:
  options:
    arch: '%{arch}'
    x86_64_v3: false
    (?):
    - arch == 'x86_64' and x86_64_v3:
        x86_64_v3: true

  overrides:
    # This along with the patches is required and has to match what gnome-build-meta is using
    freedesktop-sdk.bst: freedesktop-sdk.bst

    # One libdisplay-info. gnome-build-meta has 0.4.0 for mutter, and the XFCE
    # elements use 0.3.0 from freedesktop-sdk: both in one tree is an overlap
    # error. xfwl4 locks libdisplay-info-sys 0.3.0, which refuses 0.4. mutter
    # takes 0.2 or newer. Drop this when xfwl4 accepts 0.4.
    core-deps/libdisplay-info.bst: freedesktop-sdk.bst:components/libdisplay-info.bst

    # Replace the element so the OCI image has XFCE instead of GNOME apps
    core/meta-gnome-core-apps.bst: core/meta-xfce-core-apps.bst

    # Dakota's bootc element (v1.17.5). It has the v1.16.8 fix for the
    # `bootc switch` deadlock (brussels#353).
    gnomeos-deps/bootc.bst: gnomeos-deps/bootc.bst

    # Install dnsmasq under %{prefix}; Dakota's element, see it for the exit condition
    freedesktop-sdk-extra.bst:components/dnsmasq.bst: core/dnsmasq.bst

    # Not taken from Dakota: its Plymouth theme and os-release are Bluefin
    # branding, and its kernel modules use Dakota's Secure Boot key.

    plugins/buildstream-plugins.bst: plugins/buildstream-plugins.bst
    plugins/buildstream-plugins-community.bst: plugins/buildstream-plugins-community.bst
