# Brussels — Agent Context

Brussels is a BuildStream-based, vanilla-from-source XFCE (Wayland, xfwl4)
OCI/bootc image. Sister project of `tuna-os/tromso` (KDE + Aurora layer);
both are modeled on projectbluefin/dakota + dakota-iso. An opinionated
experience layer on top (like tromso's Aurora layer) is planned but not yet
started.

## Architecture

- **Base**: a single self-composed OCI layer (no `parent:`). The hand-picked
  OS services (systemd, kernel/initramfs, bootc, plymouth, NetworkManager...)
  come from `elements/xfce-linux/deps.bst` and `os-services.bst` (tools,
  firmware, network, printing, fonts) via the `gnome-build-meta.bst` and
  `freedesktop-sdk.bst` junctions. Login is greetd + regreet on weston's
  kiosk shell; no GNOME Shell, mutter or GDM.
- **XFCE layer**: `elements/xfce-linux/` (xfconf, libxfce4*, xfwl4 compositor,
  session config) composed in `elements/oci/layers/`, final target
  `oci/xfce-linux.bst` → `ghcr.io/tuna-os/brussels`.
- **Names**: the product, repository and image are `brussels`. The
  BuildStream names stay `xfce-linux` (`project.conf` `name:`, element
  paths, `cache-xfce-linux-*`, the `xfce-linux/` ISO directory): a rename
  there costs a full cold rebuild. `ghcr.io/tuna-os/xfce-linux` is a
  same-digest alias for installed systems; do not remove `ALIAS_NAMES`
  without the notice in `docs/migration-brussels.md`.
- **Live ISO**: `xfce-linux/` directory (Containerfile + src/) + `iso.justfile`
  recipes. See `docs/ci-and-iso-pipeline.md` for the full chain and the
  CI troubleshooting log.

## Junctions follow Dakota

The two junctions (`elements/freedesktop-sdk.bst`, `elements/gnome-build-meta.bst`)
use the refs, options and patch queues of projectbluefin/dakota. Junction
elements then have Dakota's cache keys and come from
cache.projectbluefin.io instead of a local build (tuna-os/bst-ci#142).
`follow-dakota.yml` makes the same change here when Dakota moves a ref or
changes a patch: it opens a PR on `auto/follow-dakota` each day.
Brussels adds only `patches/gnome-build-meta/0100-*.patch` (GNOME MR 4289)
and the overrides that its comments explain.

A cache server is trust: BuildStream checks no signature on what it serves,
and the result goes into the signed image. When you add a server to
`buildstream-ci.conf` or `project.conf`, add it to "Remote Build Caches" in
`SECURITY.md`; `tests/pytest/test_remote_cache_trust.py` fails otherwise.

## Reference repos are authoritative

Never invent workarounds for build issues. For infrastructure, bootc,
systemd, initramfs, OCI composition: copy patterns from
gnome-build-meta (gitlab.gnome.org/GNOME/gnome-build-meta, branch gnome-51)
and projectbluefin/dakota. For XFCE package specifics: Arch PKGBUILDs and
gitlab.xfce.org upstream.

## Commands

```bash
just bst build oci/xfce-linux.bst   # full image build (bst2 container)
just export && just lint            # OCI export + bootc container lint
just iso-sd-boot xfce-linux         # live ISO (sudo; needs podman/buildah/xorriso/mtools)
just debug=1 iso-sd-boot xfce-linux # ISO with SSH enabled (liveuser/live)
just boot-iso-vnc xfce-linux        # boot ISO, VNC on :10, serial telnet 4445
just luks-test-qemu xfce-linux      # full LUKS install e2e (needs built ISO)
```

Heavy builds should run in CI, not on a laptop.

## Gotchas (hard-won; don't reintroduce)

- `Justfile` is the single just entry point; ISO recipes live in
  `iso.justfile` via `import`. Never create a second root justfile —
  just ≥1.30 hard-errors on ambiguity and all CI dies.
- The installer frontend is `org.tunaos.InstallerXfce`, built into the ISO
  only (never into the OS image) from the digest-pinned OCI bundle
  `ghcr.io/tuna-os/bootc-installer:xfce-x86_64` (Containerfile stage
  `installer-flatpak`). Never install it from a Flatpak remote: the tuna-os
  remote is not used. Bump `INSTALLER_OCI_DIGEST` on purpose. Keep
  `install-flatpaks.sh` and `configure-live.sh` referring to the *same* app ID.
- Plymouth: the image ships plymouth; our theme replaces the GNOME watermark;
  `elements/xfce-linux/plymouth-theme.bst` shadows it (XFCE logo) and must
  keep its `runtime-depends` on the GNOME theme to win the staging order.
- Renovate handles Actions/containers; `track-bst-sources.yml`
  (`bst source track`) bumps local `.bst` refs. Junction bumps
  (freedesktop-sdk, gnome-build-meta) come from `follow-dakota.yml` and need
  review. Do not dispatch the `junctions` group of `track-bst-sources.yml`:
  it moves the junctions off Dakota's pins.
- Committed binary trees and large generated filemaps (issues #16/#17/#158)
  were dropped from git in the repo-hygiene cleanup:
  `elements/xfce-linux/` now builds all XFCE desktop components directly
  from upstream release tags (#158), retiring `xfce-binaries.bst` and the
  `xfce-wayland` fork. Chunkah component ownership now comes from the build
  itself: `elements/oci/chunkah/xfce-linux.bst` and the sidecar that
  `oci/xfce-linux.bst` writes (docs/chunkah-ownership.md). The old
  `scripts/gen-filemap.py` path is gone. Don't commit generated filemaps.
  `plugins/chunkah-ownership.*` and `scripts/ownership_metadata.py` are
  copies of Dakota's files: change them in Dakota, not here.
  `xfwl4-headers/` was removed in the #15 cleanup — vendored
  build-only headers that were never referenced by any .bst element.

## CI gate rules (hard-won)

- Never add `paths:` filters to workflows whose jobs are required checks —
  a non-reporting required check deadlocks automerge (test.yml filters were
  removed for exactly this).
- Renaming a required job means updating the branch-protection contexts in
  the same PR.
- `PUBLISH_NAME` and `ALIAS_NAMES` in `build-multirunner.yml` are the GHCR
  names; `IMAGE_NAME` is the BuildStream target and cache name. Do not
  merge them. The alias is a `skopeo copy --preserve-digests`, never a
  second `podman push`.
- Never wrap a gate in `|| echo` — that's how checks go silently dead.
- `tests/pytest/test_iso_invariants.py` encodes shipped bug classes; when
  you fix a CI/ISO bug, add an invariant there and a row to
  docs/ci-and-iso-pipeline.md.

## Working alongside Hive

This repository is worked by Hive, an automated agent fleet that claims
issues labelled `stage/010-actionable` + `approved-direction`. If you are
an agent that is not Hive, feed and unblock that pipeline rather than
running a parallel one. Canonical guidance:
<https://github.com/tuna-os/.github/blob/main/AGENTS.md#working-alongside-hive>

- Don't implement or open a PR covering a `stage/010-actionable` +
  `approved-direction` issue unless James explicitly directs you to;
  skip anything with a live `hive:claim`, `stage/020-claimed`, or
  `stage/030-pr-in-progress`.
- Shape Hive-ready issues (problem, evidence, scope, acceptance
  checklist) instead of writing parallel PRs, and never add
  `approved-direction` to your own filings — that is a human signal.
- An open PR covering an issue locks Hive out of it
  (`stage/040-covered-by-pr`), even if red or abandoned: land promptly
  or close it and release the issue. Resolve review threads promptly.
- Be CI-light: never re-run a full suite to check greenness (cancelled
  ≠ failed), don't push no-op branch updates, batch related changes.
- Label honestly (`epic` is never-claim; `stage/045-needs-decision`
  parks for a maintainer ruling) and don't strip Hive's `stage/*`,
  `agent/*`, or `hive/*` labels.
- Security-sensitive work (auth, crypto, canonicalisation,
  account-recovery, sec-check findings) stays human-gated: shape the
  issue, flag the risk, and stop.
