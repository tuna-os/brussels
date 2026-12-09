kind: manual
description: >-
  Brussels' branding from tunaos.toml ([[sibling_images]] brussels, [project],
  [defaults.branding]): fastfetch and its lettermark, /etc/issue, the project
  logo under os-release LOGO, plymouthd.defaults (the splash that
  branding.plymouth names) and the runtime branding check with its boot unit.
  scripts/render-branding.sh renders files/branding/generated/rootfs/ with
  tunaOS's scripts/branding/render-sibling-branding.py at the commit in
  branding/tunaos.pin; nothing here is written by hand.
  oci/layers/xfce-linux-stack.bst lists it after the gnomeos stack, so these
  files win over GNOME OS's.

sources:
  - kind: local
    path: files/branding/generated/rootfs

# runtime-minimal has no shell on freedesktop-sdk 26.08; see core/sandbox-tools.bst.
build-depends:
  - core/sandbox-tools.bst

depends:
  - freedesktop-sdk.bst:public-stacks/runtime-minimal.bst

variables:
  strip-binaries: ""

config:
  install-commands:
    - cp -a . "%{install-root}/"

public:
  bst:
    split-rules:
      runtime:
        (>):
          - '%{sysconfdir}/**'
          - '%{datadir}/**'
          - '%{libexecdir}/**'
          - '%{indep-libdir}/systemd/**'
