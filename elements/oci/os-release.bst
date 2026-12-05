kind: manual
description: Brussels os-release configuration (pass-through element)

# runtime-minimal has no shell on freedesktop-sdk 26.08; see core/sandbox-tools.bst.
build-depends:
  - core/sandbox-tools.bst

depends:
  - freedesktop-sdk.bst:public-stacks/runtime-minimal.bst

sources:
- kind: local
  path: files/etc/os-release

config:
  install-commands:
    - |
      mkdir -p "%{install-root}/usr/lib"
      cp os-release "%{install-root}/usr/lib/os-release"

variables:
  strip-binaries: ""



