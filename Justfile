# ISO/live/e2e recipes live in iso.justfile (kept separate for readability)
import "iso.justfile"
import "just/buildstream.just"
import "just/disk-image.just"
import "just/local-cache.just"
import "just/vm.just"

# List available commands
[group('info')]
default:
    @just --list

# ── Configuration ─────────────────────────────────────────────────────
export image_name := env("BUILD_IMAGE_NAME", "xfce-linux")
export image_tag := env("BUILD_IMAGE_TAG", "latest")
export base_dir := env("BUILD_BASE_DIR", ".")
export filesystem := env("BUILD_FILESYSTEM", "ext4")

# Same bst2 container image CI uses -- pinned by digest (tag bst2:0fadcdcabdb66c7b6cd3721072fd41abe38f5c10)
export bst2_image := env("BST2_IMAGE", "registry.gitlab.com/freedesktop-sdk/infrastructure/freedesktop-sdk-docker-images/bst2@sha256:3e1d4973335903b36c7eacfcaa1e90526e1198e90df2d969d03995039fa15b3b")

# VM settings
export vm_ram := env("VM_RAM", "8192")
export vm_cpus := env("VM_CPUS", "4")

# OCI metadata (dynamic labels)
export OCI_IMAGE_CREATED := env("OCI_IMAGE_CREATED", "")
export OCI_IMAGE_REVISION := env("OCI_IMAGE_REVISION", "")
export OCI_IMAGE_VERSION := env("OCI_IMAGE_VERSION", "latest")

# ── Show me the future ────────────────────────────────────────────────
# The full end-to-end: build the OCI image, install it to a bootable
# disk, and launch it in a QEMU VM. One command to rule them all.
[group('test')]
show-me-the-future:
    #!/usr/bin/env bash
    set -euo pipefail

    # ── Helpers ───────────────────────────────────────────
    HAS_GUM=false
    command -v gum &>/dev/null && [[ -t 1 ]] && HAS_GUM=true

    OVERALL_START=$SECONDS

    format_time() {
        local secs=$1
        if (( secs >= 3600 )); then
            printf '%dh %02dm %02ds' $((secs / 3600)) $(((secs % 3600) / 60)) $((secs % 60))
        elif (( secs >= 60 )); then
            printf '%dm %02ds' $((secs / 60)) $((secs % 60))
        else
            printf '%ds' "$secs"
        fi
    }

    step_start() {
        local name=$1
        if $HAS_GUM; then
            gum style --foreground 212 --bold "◔ ${name}..."
        else
            echo "==> ${name}..."
        fi
    }

    step_done() {
        local name=$1 elapsed=$2
        if $HAS_GUM; then
            gum style --foreground 46 "● ${name} ($(format_time "$elapsed"))"
        else
            echo "==> ${name} done ($(format_time "$elapsed"))"
        fi
    }

    step_failed() {
        local name=$1 elapsed=$2
        if $HAS_GUM; then
            gum style --foreground 196 "◍ ${name} FAILED ($(format_time "$elapsed"))"
        else
            echo "==> ${name} FAILED ($(format_time "$elapsed"))"
        fi
    }

    run_step() {
        local name=$1; shift
        step_start "$name"
        local start=$SECONDS
        if "$@"; then
            step_done "$name" $((SECONDS - start))
        else
            step_failed "$name" $((SECONDS - start))
            echo ""
            if $HAS_GUM; then
                gum style --foreground 196 --border rounded --align center --padding "1 2" \
                    'BUILD FAILED' \
                    "Failed: ${name}" \
                    "Total elapsed: $(format_time $((SECONDS - OVERALL_START)))"
            else
                echo "BUILD FAILED: ${name}"
                echo "Total elapsed: $(format_time $((SECONDS - OVERALL_START)))"
            fi
            exit 1
        fi
    }

    # ── Banner ────────────────────────────────────────────
    if $HAS_GUM; then
        TERM_WIDTH=$(tput cols 2>/dev/null || echo 80)
        BANNER_WIDTH=$((TERM_WIDTH > 62 ? 60 : TERM_WIDTH - 4))
        gum style \
            --foreground 212 \
            --border-foreground 212 \
            --border double \
            --align center \
            --width $BANNER_WIDTH \
            --margin "1 2" \
            --padding "1 4" \
            'SHOW ME THE FUTURE' \
            'Building Brussels from source and booting it in a VM'
    else
        echo ""
        echo "=== SHOW ME THE FUTURE ==="
        echo "Building Brussels from source and booting it in a VM"
    fi
    echo ""

    # ── Steps ─────────────────────────────────────────────
    run_step "Build OCI image" just build
    echo ""
    run_step "Bootable disk" just generate-bootable-image
    echo ""

    # Step 3: VM is interactive -- just announce it
    step_start "Launch VM"
    just boot-vm
    echo ""

    # ── Completion ────────────────────────────────────────
    if $HAS_GUM; then
        gum style --foreground 46 "● Launch VM"
        echo ""
        gum style \
            --foreground 46 \
            --border-foreground 46 \
            --border rounded \
            --align center \
            --width 42 \
            --padding "1 2" \
            'ALL STEPS COMPLETE' \
            "Total: $(format_time $((SECONDS - OVERALL_START)))"
    else
        echo "==> All steps complete. Total: $(format_time $((SECONDS - OVERALL_START)))"
    fi

# ── Chunkah ──────────────────────────────────────────────────────────
# Split the exported image into one layer per component with tuna-os/bst-ci's
# scripts/chunkify.sh (tuna-os/bst-ci#163), the one copy every BuildStream
# image shares. It is Dakota's method: it reads only the ownership manifest
# that `just export` bound to the image ID
# (.build-ownership/<image-id>/fakecap-manifest.tsv), applies it as
# user.component xattrs on an overlay with files/fakecap/fakecap-restore,
# and runs chunkah v0.6.0 (pinned by digest) with --prune /sysroot/.
# --max-layers 128 is the Brussels value from before this flow.
# The commit is bst_ci_rev (just/local-cache.just), which
# tests/pytest/test_cas_restore_stream.py holds equal to the
# multirunner-build.yml pin.
chunkify image_ref:
    #!/usr/bin/env bash
    set -euo pipefail
    dir="${HOME}/.cache/bst-ci/chunkify-${bst_ci_rev}"
    if [ ! -x "$dir/scripts/chunkify.sh" ]; then
        rm -rf "$dir"; git init -q "$dir"
        git -C "$dir" fetch -q --depth 1 https://github.com/tuna-os/bst-ci "${bst_ci_rev}"
        git -C "$dir" checkout -q FETCH_HEAD
    fi
    "$dir/scripts/chunkify.sh" --project-dir "{{justfile_directory()}}" --max-layers 128 "{{image_ref}}"

# ── bcvk (fast VM testing) ───────────────────────────────────────────
_ensure-bcvk:
    #!/usr/bin/env bash
    set -euo pipefail
    if command -v bcvk &>/dev/null; then
        exit 0
    fi
    echo "bcvk not found. Attempting to install via cargo..."
    if command -v cargo &>/dev/null; then
        cargo install --locked --git https://github.com/bootc-dev/bcvk bcvk
    else
        echo "ERROR: bcvk is not installed and cargo is not available for auto-install." >&2
        exit 1
    fi

[group('test')]
boot-fast: _ensure-bcvk
    #!/usr/bin/env bash
    set -euo pipefail

    SUDO_CMD=""
    if [ "$(id -u)" -ne 0 ]; then
        SUDO_CMD="sudo"
    fi

    if ! $SUDO_CMD podman image exists "{{image_name}}:{{image_tag}}"; then
        echo "ERROR: Image '{{image_name}}:{{image_tag}}' not found in podman." >&2
        echo "Run 'just build' first to build and export the OCI image." >&2
        exit 1
    fi

    echo "==> Booting {{image_name}}:{{image_tag}} in ephemeral VM (bcvk)..."
    $SUDO_CMD bcvk ephemeral run-ssh \
        --memory "{{vm_ram}}M" \
        --vcpus "{{vm_cpus}}" \
        "localhost/{{image_name}}:{{image_tag}}"

[group('info')]
inspect: _ensure-bcvk
    #!/usr/bin/env bash
    set -euo pipefail

    SUDO_CMD=""
    if [ "$(id -u)" -ne 0 ]; then
        SUDO_CMD="sudo"
    fi

    $SUDO_CMD bcvk images list

# ── Lint ─────────────────────────────────────────────────────────────
[group('test')]
lint:
    #!/usr/bin/env bash
    set -euo pipefail

    SUDO_CMD=""
    if [ "$(id -u)" -ne 0 ]; then
        SUDO_CMD="sudo"
    fi

    echo "==> Linting {{image_name}}:{{image_tag}} with bootc container lint..."
    # Keep --pull=never to lint the local exported image; bootc lint needs no privileged container.
    $SUDO_CMD podman run --rm --pull=never \
        "{{image_name}}:{{image_tag}}" \
        bootc container lint

    # No account may have an empty password field: that is a login with no
    # password. This reads the exported image, so it also covers the junctions.
    echo "==> Checking {{image_name}}:{{image_tag}} for accounts with an empty password..."
    $SUDO_CMD podman run --rm --pull=never \
        "{{image_name}}:{{image_tag}}" \
        cat /etc/passwd /etc/shadow | ./scripts/check-empty-passwords.sh

    # sudo must ask for the password.
    echo "==> Checking the sudo rules of {{image_name}}:{{image_tag}}..."
    $SUDO_CMD podman run --rm --pull=never \
        "{{image_name}}:{{image_tag}}" \
        sh -c 'cat /etc/sudoers && for rule in /etc/sudoers.d/*; do echo; cat "$rule" || exit 1; done' \
        | ./scripts/check-sudo-rules.sh

    # The login manager must ask who logs in. This reads the mounted image,
    # because a configuration file that is not there is a correct result.
    echo "==> Checking {{image_name}}:{{image_tag}} for an automatic login..."
    trap '$SUDO_CMD podman image umount "{{image_name}}:{{image_tag}}" >/dev/null || true' EXIT
    MOUNT=$($SUDO_CMD podman image mount "{{image_name}}:{{image_tag}}")
    $SUDO_CMD ./scripts/check-autologin.sh "$MOUNT"

# ── Dashboard ────────────────────────────────────────────────────────
[group('build')]
dashboard:
    #!/usr/bin/env bash
    set -euo pipefail
    python3 "{{justfile_directory()}}/tools/bst-dashboard.py" \
        --log /var/tmp/{{image_name}}-build.log \
        --target oci/{{image_name}}.bst \
        --project "{{justfile_directory()}}" &>/tmp/bst-dashboard.log &
    disown
    echo "Dashboard starting (log: /tmp/bst-dashboard.log)"
