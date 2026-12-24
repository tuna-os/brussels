# Apple Silicon (Aurora Silicon)

`-o arch aarch64 -o aurora true` builds for Apple Silicon Macs with the
[Aurora Silicon](https://github.com/aurora-silicon) kernel, Mesa, aura, U-Boot
and firmware handoff. The option defaults to off, and other builds have the same
element keys as without it. No workflow publishes an Aurora image.

```sh
BST_FLAGS="-o arch aarch64 -o aurora true" just bst build oci/xfce-linux.bst
```

`elements/aurora/`, `files/aurora/` and `patches/aurora/` come from
[tuna-os/ohio](https://github.com/tuna-os/ohio) at
`287c2c99f3e03a04c24b4140b784a71773c9550f` (tuna-os/ohio#389). Its
`docs/aurora.md` describes the elements, how to install and update the boot
chain, and the source pins that have to move together.

## How this repository uses them

The kernel replaces `components/linux.bst`. `vm/mesa-default.bst` is overridden with `aurora/mesa-default.bst`, and
`elements/xfce-linux/deps.bst` names that junction element rather than `core/mesa-default.bst`.

gnome-build-meta's `oci/initramfs/deps.bst` is overridden with
`aurora/initramfs-deps.bst`, and its `signed-modules.bst` with
`aurora/unsigned-modules.bst`: this kernel does not trust that signing key.

`aurora/system.bst` (firmware handoff and boot chain) is added to the image's
package stack.

## Not proven

Nothing here has booted on a Mac, and no full image has been built.
