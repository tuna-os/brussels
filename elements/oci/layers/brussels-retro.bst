kind: compose
description: |
  The files that turn the xfce-linux image into brussels-retro. Only
  this tree is built here: variants/retro/Containerfile lays it over the
  exported xfce-linux image, so the variant reuses every base layer and
  costs one small layer (docs/retro.md).

  The elements have no runtime dependencies, so the compose holds their
  own files and nothing from the base image.

build-depends:
- retro/theme.bst
- retro/config.bst
