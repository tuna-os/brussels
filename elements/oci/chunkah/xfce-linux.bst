# Chunkah ownership for the exact oci/layers/xfce-linux.bst compose
# artifact. The plugin (plugins/chunkah-ownership.py, a copy of Dakota's)
# reads the layer and the element manifests of its inputs. It does not
# compose the layer a second time. oci/xfce-linux.bst checks it against the
# staged layer and binds it to the finished OCI archive.
#
# The layer composes xfce-linux-runtime.bst, which is itself a compose of
# the stack. A compose artifact hides its inputs, so the provenance roots
# are the stack and gcc, the inputs of the two composes. A path that no
# element claims (prepare-image, sysusers, dconf output) falls back to the
# integration owner.
kind: chunkah-ownership

build-depends:
  - oci/layers/xfce-linux.bst
  - oci/layers/xfce-linux-stack.bst
  - freedesktop-sdk.bst:components/gcc.bst

config:
  layer-dependency: oci/layers/xfce-linux.bst
  provenance-dependencies:
    - oci/layers/xfce-linux-stack.bst
    - components/gcc.bst
