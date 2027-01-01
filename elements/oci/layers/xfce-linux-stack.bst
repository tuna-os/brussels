kind: stack
description: XFCE Linux stack — freedesktop-sdk base plus XFCE desktop

depends:
  # XFCE Linux dependencies and applications
  - xfce-linux/deps.bst
  # Branding from tunaos.toml (scripts/render-branding.sh). Last, so the
  # os-release, /etc/issue, fastfetch and plymouthd.defaults here replace
  # GNOME OS's in the layer.
  - oci/os-release.bst
  - xfce-linux/branding.bst
  # Prints the verdict of .github/workflows/boot-gate.yml.
  - xfce-linux/boot-contract.bst

public:
  bst:
    integration-commands:
      # Wipe /var (may contain build-time state) and recreate with correct structure
      # bootc needs /boot, /sysroot/ostree and the ostree symlink (as
      # gnome-build-meta's oci/gnomeos/stack.bst created them)
      - mkdir -p /boot /sysroot/ostree
      - ln -sf sysroot/ostree /ostree
      - touch /etc/machine-id
      - rm -rfv /home /root /opt /mnt /srv /var
      - mkdir -p /var/home /var/roothome /var/opt /var/mnt /var/srv /var/tmp
      - ln -s var/home /home
      - ln -s var/roothome /root
      - ln -s var/opt /opt
      - ln -s var/mnt /mnt
      - ln -s var/srv /srv
      # greetd + regreet (hosted by weston's kiosk shell) is the display
      # manager. The image ships no user account (brussels#342); the
      # installer creates the first one, and the live medium writes its own
      # initial_session for liveuser.
      - systemctl enable greetd
      - systemctl set-default graphical.target
      # Enable SSH
      #
      # No authorized_keys and no PermitRootLogin override are baked in here.
      # A key committed to this element is a key in every published image, so
      # whoever holds the private half can log in as root on every machine
      # that installs xfce-linux; an image cannot rotate or revoke it.
      # `PermitRootLogin yes` would let root log in with a password.
      #
      # sshd stays enabled, and OpenSSH's default PermitRootLogin
      # (prohibit-password) still accepts a root login by key. To reach a VM
      # over SSH, add your own public key to the deployment instead, for
      # example:
      #
      #   just vm-ip xfce-linux
      #   ssh-copy-id <user>@<ip>        # the account the installer created
      #
      # or drop a key into /root/.ssh/authorized_keys from the live session
      # before first boot.
      - systemctl enable sshd || true
