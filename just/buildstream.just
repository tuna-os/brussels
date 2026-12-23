# ── BuildStream wrapper ──────────────────────────────────────────────
# Runs any bst command inside the bst2 container via podman.
# Set BST_FLAGS env var to prepend flags (e.g. --no-interactive --config ...).
# Usage: just bst build oci/xfce-linux.bst
#        just bst show oci/xfce-linux.bst
#        BST_FLAGS="--no-interactive" just bst build oci/xfce-linux.bst
[group('dev')]
bst *ARGS:
    #!/usr/bin/env bash
    set -euo pipefail
    # BST_CACHE_DIR selects a different cache directory, for example a
    # throwaway one for `just bootstrap-cache` experiments.
    CACHE_DIR="${BST_CACHE_DIR:-${HOME}/.cache/buildstream}"
    mkdir -p "$CACHE_DIR"
    # BST_FLAGS env var allows CI to inject --no-interactive, etc.
    # Word-splitting is intentional here (flags are space-separated).
    # shellcheck disable=SC2086
    podman run --rm \
        --privileged \
        --device /dev/fuse \
        --network=host \
        -v "{{justfile_directory()}}:/src:rw" \
        -v "${CACHE_DIR}:/root/.cache/buildstream:rw" \
        -w /src \
        "{{bst2_image}}" \
        bash -c 'bst --colors "$@"' -- ${BST_FLAGS:-} {{ARGS}}


# ── Build log ─────────────────────────────────────────────────────────
# Run build in background, log to /var/tmp/{{image_name}}-build.log, tail it
[group('build')]
bst-build *ARGS:
    #!/usr/bin/env bash
    set -euo pipefail
    LOG=/var/tmp/{{image_name}}-build.log
    echo "=== Build started at \$(date) ===" > "\$LOG"
    BST_FLAGS="--max-jobs \$((\$(nproc) / 2)) --fetchers \$(nproc) \${BST_FLAGS:-}"
    just bst build \${ARGS:-oci/{{image_name}}.bst} >> "\$LOG" 2>&1 &
    echo "BST PID: \$! — tailing \$LOG (Ctrl-C stops tail, build continues)"
    tail -f "\$LOG"

[group('build')]
log:
    tail -f /var/tmp/{{image_name}}-build.log

# ── Build ─────────────────────────────────────────────────────────────
# Build the OCI image, load it into podman, and chunkify the result.
[group('build')]
build:
    #!/usr/bin/env bash
    set -euo pipefail

    echo "==> Building OCI image with BuildStream (inside bst2 container)..."
    just bst build oci/{{image_name}}.bst

    just export

# ── Export ─────────────────────────────────────────────────────────────
# Checkout the built OCI image from BuildStream and load it into podman.
# Assumes `bst build oci/{{image_name}}.bst` has already completed.
#
# Uses SUDO_CMD to handle root vs non-root: CI runs as root (no sudo),
# local dev needs sudo for podman access to containers-storage.
#
# The Chunkah ownership flow is Dakota's (docs/chunkah-ownership.md):
# oci/xfce-linux.bst writes .dakota/ownership-final.json next to its OCI
# layout. This recipe checks that sidecar against the squashed image and
# binds the result to the final image ID in .build-ownership/<image-id>/.
# `just chunkify` accepts only that bound manifest.
[group('build')]
export:
    #!/usr/bin/env bash
    set -euo pipefail

    # Use sudo unless already root (CI runners are root)
    SUDO_CMD=""
    if [ "$(id -u)" -ne 0 ]; then
        SUDO_CMD="sudo"
    fi

    # CI checks the artifact out in its own step and then deletes the CAS
    # before calling this recipe, because the ~100 GB cache and the squashed
    # image do not fit on a GitHub runner together (#159). With
    # EXPORT_REUSE_CHECKOUT=1, .build-out is already the artifact and must not
    # be re-requested from BuildStream — by then the cache it would read is
    # gone. Unset, the default, keeps the original one-command behaviour for
    # local use.
    if [ "${EXPORT_REUSE_CHECKOUT:-0}" = "1" ]; then
        if [ ! -d .build-out ]; then
            echo "ERROR: EXPORT_REUSE_CHECKOUT=1 but .build-out is missing" >&2
            exit 1
        fi
        echo "==> Reusing the existing .build-out checkout..."
    else
        echo "==> Exporting OCI image..."
        rm -rf .build-out
        just bst artifact checkout oci/{{image_name}}.bst --directory /src/.build-out
    fi
    rm -rf .build-ownership-source
    SIDECAR=.build-out/.dakota/ownership-final.json
    if [ ! -f "$SIDECAR" ] || [ -L "$SIDECAR" ]; then
        echo "ERROR: oci/{{image_name}}.bst did not produce a regular ownership sidecar" >&2
        exit 1
    fi
    mkdir -p .build-ownership-source
    cp --no-dereference "$SIDECAR" .build-ownership-source/ownership-oci.json

    # Load the multi-layer OCI image and squash into a single layer.
    echo "==> Loading and squashing OCI image..."
    IMAGE_ID=$($SUDO_CMD podman pull -q oci:.build-out)
    IMAGE_ID=${IMAGE_ID#sha256:}
    if [[ ! "$IMAGE_ID" =~ ^[0-9a-f]{64}$ ]]; then
        echo "ERROR: Podman returned an invalid loaded image ID: $IMAGE_ID" >&2
        exit 1
    fi
    rm -rf .build-out

    # Build label arguments for dynamic OCI metadata
    LABEL_ARGS=""
    if [ -n "${OCI_IMAGE_CREATED}" ]; then
        LABEL_ARGS="${LABEL_ARGS} --label org.opencontainers.image.created=${OCI_IMAGE_CREATED}"
    fi
    if [ -n "${OCI_IMAGE_REVISION}" ]; then
        LABEL_ARGS="${LABEL_ARGS} --label org.opencontainers.image.revision=${OCI_IMAGE_REVISION}"
    fi
    if [ -n "${OCI_IMAGE_VERSION}" ]; then
        LABEL_ARGS="${LABEL_ARGS} --label org.opencontainers.image.version=${OCI_IMAGE_VERSION}"
    fi

    # Squash, inject build-date VERSION_ID, remove the GNOME session entries
    # and the GNOME first-run, and apply dynamic labels. Also remove
    # wheel-nopasswd: GNOME OS ships that freedesktop-sdk rule for test VMs, and
    # it gives every administrator root with no password (brussels#290). The
    # `wheel` rule next to it stays, so sudo still works. The removal happens
    # here, on the loaded image, because the squash writes a single layer: a
    # layer-level whiteout in the BuildStream layer made `podman pull` fail
    # ("duplicates of file paths not supported", run 46247113959). Brussels is
    # XFCE only; the greeter is greetd + regreet on weston's kiosk shell.
    # The removals below only guard against GNOME entries from a future dependency.
    #
    # weston is here for the greeter only. Its session file must go: regreet
    # preselected it, so Login started a bare Weston and not XFCE.
    #
    # XFCE_ONLY_REMOVE is the one list of removed paths: the RUN below and
    # the ownership sidecar both use it. A `*` matches in the last component
    # only. Each change keeps the old mtime of the file or directory, as in
    # Dakota: the ownership check accepts no other change, and a new mtime
    # changes the Chunkah layer that holds the directory.
    XFCE_ONLY_REMOVE=(
        '/usr/share/wayland-sessions/gnome*.desktop'
        '/usr/share/wayland-sessions/weston*.desktop'
        '/usr/share/xsessions/gnome*.desktop'
        '/usr/share/applications/gnome-initial-setup.desktop'
        '/usr/share/applications/org.gnome.Tour.desktop'
        '/etc/xdg/autostart/gnome-initial-setup*.desktop'
        '/usr/share/gnome-session/sessions/gnome-initial-setup.session'
        '/etc/sudoers.d/wheel-nopasswd'
    )
    REMOVE_CMDS=""
    for dir in $(printf '%s\n' "${XFCE_ONLY_REMOVE[@]}" | xargs -n1 dirname | sort -u); do
        names=""
        for pattern in "${XFCE_ONLY_REMOVE[@]}"; do
            [ "$(dirname "$pattern")" = "$dir" ] && names="$names $pattern"
        done
        REMOVE_CMDS="${REMOVE_CMDS} && if [ -d $dir ]; then M=\"\$(stat -c %y $dir)\" && rm -f$names && touch -d \"\$M\" $dir; fi"
    done
    DATE_TAG="$(date -u +%Y%m%d)"
    # shellcheck disable=SC2016,SC2086
    {
        printf 'FROM %s\n' "$IMAGE_ID"
        printf 'RUN OS_RELEASE_MTIME="$(stat -c %%y /usr/lib/os-release)" \\\n'
        printf '    && USR_LIB_MTIME="$(stat -c %%y /usr/lib)" \\\n'
        printf '    && sed -i "s/^VERSION_ID=.*/VERSION_ID=\\"%s\\"/" /usr/lib/os-release \\\n' "$DATE_TAG"
        printf '    && sed -i "s/^IMAGE_VERSION=.*/IMAGE_VERSION=\\"%s\\"/" /usr/lib/os-release \\\n' "$DATE_TAG"
        printf '    && touch -d "$OS_RELEASE_MTIME" /usr/lib/os-release \\\n'
        printf '    && touch -d "$USR_LIB_MTIME" /usr/lib \\\n'
        printf '    %s \\\n' "$REMOVE_CMDS"
        printf '    && test -f /usr/share/wayland-sessions/xfwl4.desktop \\\n'
        printf '    && test "$(ls /usr/share/wayland-sessions)" = xfwl4.desktop \\\n'
        printf '    && ! ls /usr/share/wayland-sessions/gnome*.desktop /usr/share/xsessions/gnome*.desktop 2>/dev/null\n'
    } | $SUDO_CMD podman build --pull=never --security-opt label=type:unconfined_t --squash-all ${LABEL_ARGS} \
        --iidfile .build-ownership-source/final-image-id -t "{{image_name}}:{{image_tag}}" -f - .
    $SUDO_CMD podman rmi "$IMAGE_ID" || true

    # Validate the actual squashed root once and bind its generated TSV to the
    # immutable final image ID. Chunkify refuses any tag-only/stale manifest.
    FINAL_IMAGE_ID=$(cat .build-ownership-source/final-image-id)
    FINAL_IMAGE_ID=${FINAL_IMAGE_ID#sha256:}
    if [[ ! "$FINAL_IMAGE_ID" =~ ^[0-9a-f]{64}$ ]]; then
        echo "ERROR: Podman returned an invalid final image ID: $FINAL_IMAGE_ID" >&2
        exit 1
    fi
    OWNERSHIP_DIR=".build-ownership/${FINAL_IMAGE_ID}"
    rm -rf "$OWNERSHIP_DIR"
    mkdir -p "$OWNERSHIP_DIR"
    REMOVE_ARGS=()
    for pattern in "${XFCE_ONLY_REMOVE[@]}"; do REMOVE_ARGS+=(--remove "$pattern"); done
    python3 scripts/ownership_export_removals.py \
        --sidecar .build-ownership-source/ownership-oci.json \
        --output "$OWNERSHIP_DIR/ownership-source.json" "${REMOVE_ARGS[@]}"
    MOUNT=$($SUDO_CMD podman image mount "$FINAL_IMAGE_ID")
    cleanup_ownership() { $SUDO_CMD podman image umount "$FINAL_IMAGE_ID" >/dev/null 2>&1 || true; }
    trap cleanup_ownership EXIT
    OWNERSHIP_ARCH=$($SUDO_CMD podman image inspect --format '{{"{{"}}.Architecture{{"}}"}}' "$FINAL_IMAGE_ID")
    # The mounted root belongs to the same privileged store as Podman. Hashing
    # root-only files must use that privilege too, not the invoking user's UID.
    $SUDO_CMD python3 scripts/ownership_metadata.py rebind-exported \
        --root "$MOUNT" --sidecar "$OWNERSHIP_DIR/ownership-source.json" \
        --image-id "$FINAL_IMAGE_ID" --arch "$OWNERSHIP_ARCH" --variant default \
        --output "$OWNERSHIP_DIR/ownership-final.json" \
        --manifest "$OWNERSHIP_DIR/fakecap-manifest.tsv"
    if [ -n "$SUDO_CMD" ]; then
        $SUDO_CMD chown --reference="$OWNERSHIP_DIR" \
            "$OWNERSHIP_DIR/ownership-final.json" "$OWNERSHIP_DIR/fakecap-manifest.tsv"
    fi
    printf '%s\n' "$FINAL_IMAGE_ID" > "$OWNERSHIP_DIR/image-id"
    cleanup_ownership
    trap - EXIT
    rm -rf .build-ownership-source

    echo "==> Export complete. Image loaded as {{image_name}}:{{image_tag}}"
    $SUDO_CMD podman images | grep -E "{{image_name}}|REPOSITORY" || true

    # Match Dakota's post-export flow so the boot image is chunkified before bootc.
    just chunkify "{{image_name}}:{{image_tag}}"

# ── Clean ─────────────────────────────────────────────────────────────
# Remove generated artifacts (disk image, OVMF vars, build output).
[group('build')]
clean:
    rm -f bootable.raw .ovmf-vars.fd
    rm -rf .build-out

# ── Containerfile build (alternative) ────────────────────────────────
[group('build')]
build-containerfile $image_name=image_name:
    sudo podman build --security-opt label=type:unconfined_t --squash-all -t "${image_name}:latest" .


# ── Variants ──────────────────────────────────────────────────────────
# Build a variant image on top of the exported base image. A variant is a
# file tree (oci/layers/brussels-<variant>.bst) laid over {{image_name}}
# by variants/<variant>/Containerfile; see docs/retro.md.
# With EXPORT_REUSE_CHECKOUT=1 (CI), .build-out-<variant> is already checked out.
[group('build')]
export-variant variant="retro":
    #!/usr/bin/env bash
    set -euo pipefail
    SUDO_CMD=""
    if [ "$(id -u)" -ne 0 ]; then
        SUDO_CMD="sudo"
    fi
    out=".build-out-{{variant}}"
    if [ "${EXPORT_REUSE_CHECKOUT:-0}" != "1" ]; then
        just bst build oci/layers/brussels-{{variant}}.bst
        rm -rf "$out"
        just bst artifact checkout oci/layers/brussels-{{variant}}.bst --directory "/src/$out"
    fi
    test -d "$out"
    LABEL_ARGS=()
    [ -n "${OCI_IMAGE_CREATED}" ] && LABEL_ARGS+=(--label "org.opencontainers.image.created=${OCI_IMAGE_CREATED}")
    [ -n "${OCI_IMAGE_REVISION}" ] && LABEL_ARGS+=(--label "org.opencontainers.image.revision=${OCI_IMAGE_REVISION}")
    [ -n "${OCI_IMAGE_VERSION}" ] && LABEL_ARGS+=(--label "org.opencontainers.image.version=${OCI_IMAGE_VERSION}")
    $SUDO_CMD podman build --pull=never --security-opt label=type:unconfined_t \
        --build-arg "BASE_IMAGE=localhost/{{image_name}}:{{image_tag}}" \
        "${LABEL_ARGS[@]}" \
        -f variants/{{variant}}/Containerfile \
        -t "brussels-{{variant}}:{{image_tag}}" "$out"
    rm -rf "$out"
    echo "==> Variant image loaded as brussels-{{variant}}:{{image_tag}}"
