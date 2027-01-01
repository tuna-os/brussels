kind: import
description: |
  The generate-initramfs module for Apple Silicon. Staged only into the
  initramfs build (aurora/initramfs-deps.bst), not into the image.

depends:
- aurora/firmware.bst

config:
  target: '%{datadir}/generate-initramfs/modules/60-aurora'

sources:
- kind: local
  path: files/aurora/initramfs
