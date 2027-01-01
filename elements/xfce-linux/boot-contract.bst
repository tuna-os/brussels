kind: manual
description: >-
  The desktop contract that the boot gate reads from the console
  (.github/workflows/boot-gate.yml, tunaOS scripts/corral-boot-gate.sh).
  The unit runs only with the kernel argument tunaos.e2e.

sources:
- kind: local
  path: files/boot-contract

# runtime-minimal has no shell on freedesktop-sdk 26.08; see core/sandbox-tools.bst.
build-depends:
- core/sandbox-tools.bst

depends:
- freedesktop-sdk.bst:public-stacks/runtime-minimal.bst

variables:
  strip-binaries: ""

config:
  install-commands:
  - bash ./install.sh "%{install-root}"

public:
  bst:
    split-rules:
      runtime:
        (>):
        - '%{libexecdir}/**'
        - '%{indep-libdir}/systemd/**'
