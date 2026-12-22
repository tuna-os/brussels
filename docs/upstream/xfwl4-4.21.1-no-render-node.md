# Upstream report draft: xfwl4 4.21.1 cannot start on a GPU without a render node

**Status:** Draft only; not filed. With virgl enabled, the screenshot VM
provides a DRM render node and the xfwl4 session starts. The remaining capture
failure was QEMU's host-side `egl-headless` display on vgem, not xfwl4. This
report stays unfiled unless xfwl4 still fails when a render node is present.

**Title:** TTY backend fails to initialize on virtio-vga without a virgl render
node

## Summary

The xfwl4 4.21.1 TTY session exits during startup in the Brussels QEMU
screenshot VM, before the XFCE panel or applications start. The VM uses
`virtio-vga` without virgl (`[drm] features: -virgl`).

## Observed log

From the failed screenshot run
[50710955153](https://github.com/tuna-os/brussels/actions/runs/50710955153),
`serial.log` around 155.4 seconds:

```text
Unable to become drm master
failed to initialize gpu err=NoRenderNode
ERROR xfwl4: Failed to initialize primary GPU node
```

GDM closes the demo session, so no Thunar frame, terminal startup, or
`os-release` screenshot is captured. This run does not establish whether the
window-frame damage gap exists on a working xfwl4 session.

## Source notes

The TTY backend in 4.21.1 uses `GbmGlesBackend<GlesRenderer, DrmDeviceFd>` and
initializes an EGL/GLES renderer for its primary GPU
([`src/backend/udev/mod.rs`](https://gitlab.xfce.org/xfce/xfwl4/-/blob/xfwl4-4.21.1/src/backend/udev/mod.rs)).
Its CLI exposes a DRM device path and GLES feature toggles, but no renderer or
software-renderer selection
([`src/app/cli.rs`](https://gitlab.xfce.org/xfce/xfwl4/-/blob/xfwl4-4.21.1/src/app/cli.rs)).
The README documents backend selection but no software-renderer fallback.
The TTY path therefore has no evident pixman fallback; setting
`LIBGL_ALWAYS_SOFTWARE` cannot create the missing DRM render node.

## Request

Could the TTY backend support a software-rendering path or otherwise start on
DRM devices without a render node, where feasible? If this hardware is
intentionally unsupported, documenting that constraint would help downstream
headless/QEMU users.
