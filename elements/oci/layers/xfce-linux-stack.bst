kind: stack
description: XFCE Linux stack — freedesktop-sdk base plus XFCE desktop

depends:
  # XFCE Linux dependencies and applications
  - xfce-linux/deps.bst
  # gnome-build-meta gnomeos stack (provides freedesktop-sdk base)
  - gnome-build-meta.bst:oci/gnomeos/stack.bst
  # Branding from tunaos.toml (scripts/render-branding.sh). Last, so the
  # os-release, /etc/issue, fastfetch and plymouthd.defaults here replace
  # GNOME OS's in the layer.
  - oci/os-release.bst
  - xfce-linux/branding.bst

public:
  bst:
    integration-commands:
      # Wipe /var (may contain build-time state) and recreate with correct structure
      - rm -rfv /home /root /opt /mnt /srv /var
      - mkdir -p /var/home /var/roothome /var/opt /var/mnt /var/srv /var/tmp
      - ln -s var/home /home
      - ln -s var/roothome /root
      - ln -s var/opt /opt
      - ln -s var/mnt /mnt
      - ln -s var/srv /srv
      # Disable GNOME services that interfere with XFCE
      - systemctl disable gnome-initial-setup || true
      - systemctl enable gdm || true
      # Skip GNOME Initial Setup for new users
      - mkdir -p /etc/skel/.config
      - touch /etc/skel/.config/gnome-initial-setup-done
      # Force remove initial-setup autostart
      - rm -f /usr/share/applications/gnome-initial-setup.desktop
      - rm -f /etc/xdg/autostart/gnome-initial-setup.desktop
      - rm -f /usr/share/gnome-session/sessions/gnome-initial-setup.session
      # Configure GDM for XFCE: the xfwl4 session is the default, and nobody
      # logs in automatically. The image ships no user account (brussels#342);
      # the installer creates the first one, and the live medium writes its
      # own autologin for liveuser.
      #
      # GDM reads the session for a user with no saved session from
      # FallbackSession (daemon/gdm-session.c, get_fallback_session_name);
      # it has no DefaultSession key. Without FallbackSession, GDM looks for
      # "gnome", which `just export` removes, and then takes the first
      # session name in sort order, which is the greeter's own gnome-login:
      # a new user signs in and gets the login screen again.
      - mkdir -p /etc/gdm
      - |
        cat > /etc/gdm/custom.conf <<EOF
        [daemon]
        FallbackSession=xfwl4
        DefaultSession=xfwl4

        [debug]
        Enable=true
        EOF
      # Enable SSH
      #
      # No authorized_keys and no PermitRootLogin override are baked in here.
      # A key committed to this element is a key in every published image, so
      # whoever holds the private half can log in as root on every machine
      # that installs xfce-linux; an image cannot rotate or revoke it, and
      # `PermitRootLogin yes` additionally re-enabled root password
      # authentication on top of the empty root password this image ships.
      #
      # sshd stays enabled, and OpenSSH's default PermitRootLogin
      # (prohibit-password) still accepts a root login by key. To reach a VM
      # over SSH, add your own public key to the deployment instead, for
      # example:
      #
      #   just vm-ip xfce-linux
      #   ssh-copy-id root@<ip>          # once, from the console session
      #
      # or drop a key into /root/.ssh/authorized_keys from the live session
      # before first boot.
      - systemctl enable sshd || true
