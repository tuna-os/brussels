# The Aurora kernel's modules as built: unsigned. gnome-build-meta's
# signed-modules.bst signs with a key this kernel does not trust
# (files/aurora/linux/ohio.config). A copy of tuna-os/ohio's
# elements/bluefin/unsigned-modules.bst.

kind: manual

build-depends:
- core/sandbox-tools.bst
- filename: freedesktop-sdk.bst:components/linux.bst
  strict: true
- freedesktop-sdk.bst:public-stacks/runtime-minimal.bst

variables:
  strip-binaries: ""

config:
  install-commands:
  - |
    mkdir -p "%{install-root}/usr/lib"
    cp -rT /usr/lib/modules "%{install-root}/usr/lib/modules"

  - |
    # The kernel element puts the debug vmlinux (~0.5 GB) and System.map in
    # its devel domain, but split rules belong to the element that owns the
    # files and this copy would ship them untagged. Nothing in the image
    # reads them: BTF consumers use /sys/kernel/btf/vmlinux.
    rm -f "%{install-root}"/usr/lib/modules/*/vmlinux \
          "%{install-root}"/usr/lib/modules/*/System.map

  - |
    # 25.08 kernels install vmlinuz to /boot; 26.08 kernels ship it inside
    # /usr/lib/modules/<ver>/ already. Handle both, then prove it's there.
    version="$(ls -1 /usr/lib/modules | head -n1)"
    if [ -f /boot/vmlinuz ]; then
      cp /boot/vmlinuz "%{install-root}/usr/lib/modules/${version}"
    fi
    test -f "%{install-root}/usr/lib/modules/${version}/vmlinuz"
