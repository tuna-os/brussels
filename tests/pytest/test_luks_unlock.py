import hashlib
import sys
import os
import tempfile
import unittest
from unittest.mock import patch, MagicMock, mock_open

# Dynamically import luks-unlock.py which has a hyphen in its name
import importlib.util

spec = importlib.util.spec_from_file_location(
    "luks_unlock",
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../xfce-linux/src/luks-unlock.py"))
)
luks_unlock = importlib.util.module_from_spec(spec)
sys.modules["luks_unlock"] = luks_unlock
spec.loader.exec_module(luks_unlock)


class TestLuksUnlock(unittest.TestCase):

    # ── qemu_check_serial Tests ────────────────────────────────────────────────

    @patch("builtins.open", new_callable=mock_open)
    def test_qemu_check_serial_file_not_found(self, mock_file):
        # If the file does not exist, it should return "" gracefully
        mock_file.side_effect = FileNotFoundError()
        result = luks_unlock.qemu_check_serial("dummy.log")
        self.assertEqual(result, "")

    @patch("builtins.open", new_callable=mock_open, read_data="Please enter passphrase for disk /dev/vda:")
    def test_qemu_check_serial_plymouth(self, mock_file):
        # Check that it identifies "plymouth" passphrase prompt
        result = luks_unlock.qemu_check_serial("dummy.log")
        self.assertEqual(result, "plymouth")

    @patch("builtins.open", new_callable=mock_open, read_data="[  OK  ] Started greetd.service - Greeter Daemon.")
    def test_qemu_check_serial_greetd_started(self, mock_file):
        # Check that it identifies "greetd" when service starts
        result = luks_unlock.qemu_check_serial("dummy.log")
        self.assertEqual(result, "greetd")

    @patch("builtins.open", new_callable=mock_open, read_data="Started Greeter Daemon.")
    def test_qemu_check_serial_greetd_display_manager(self, mock_file):
        # Check that it identifies "greetd" with alternate display manager string
        result = luks_unlock.qemu_check_serial("dummy.log")
        self.assertEqual(result, "greetd")

    @patch("builtins.open", new_callable=mock_open, read_data="\x1b[1;31m  OK  ] Started \x1b[0m\ngreetd.service\n- Greeter Daemon…")
    def test_qemu_check_serial_greetd_with_ansi_escapes(self, mock_file):
        # Check that it strips ANSI escape codes and collapses whitespace
        result = luks_unlock.qemu_check_serial("dummy.log")
        self.assertEqual(result, "greetd")

    @patch("builtins.open", new_callable=mock_open, read_data="[  OK  ] Started gdm.service - GNOME Display Manager.")
    def test_qemu_check_serial_gdm_started(self, mock_file):
        # GDM payload (published image before the greetd composition)
        self.assertEqual(luks_unlock.qemu_check_serial("dummy.log"), "gdm")

    @patch("builtins.open", new_callable=mock_open, read_data="Started GNOME Display Manager.")
    def test_qemu_check_serial_gdm_display_manager(self, mock_file):
        self.assertEqual(luks_unlock.qemu_check_serial("dummy.log"), "gdm")

    @patch("builtins.open", new_callable=mock_open, read_data="[  OK  ] Started gnome-initial-setup.service")
    def test_qemu_check_serial_gnome_initial_setup(self, mock_file):
        self.assertEqual(luks_unlock.qemu_check_serial("dummy.log"), "gnome-initial-setup")

    @patch("builtins.open", new_callable=mock_open, read_data="Entering emergency mode. Exit shell to continue.")
    def test_qemu_check_serial_emergency_mode(self, mock_file):
        # Check that it identifies "emergency"
        result = luks_unlock.qemu_check_serial("dummy.log")
        self.assertEqual(result, "emergency")

    @patch("builtins.open", new_callable=mock_open, read_data="Some other boot log lines with no markers...")
    def test_qemu_check_serial_no_marker(self, mock_file):
        # Check that it returns empty string if no markers are present
        result = luks_unlock.qemu_check_serial("dummy.log")
        self.assertEqual(result, "")

    def test_qemu_check_serial_tolerates_invalid_utf8(self):
        # A non-UTF-8 byte in the serial log must not raise UnicodeDecodeError
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "serial.log")
            with open(log, "wb") as f:
                f.write(b"\xff\xfe noise\n[  OK  ] Started greetd.service - Greeter Daemon.\n")
            self.assertEqual(luks_unlock.qemu_check_serial(log), "greetd")

    # ── virsh_dhcp_ip Tests ────────────────────────────────────────────────────

    @patch("subprocess.run")
    def test_virsh_dhcp_ip_found(self, mock_run):
        # Mock subprocess to return lease table output
        mock_proc = MagicMock()
        mock_proc.stdout = (
            " Expiry Time          MAC address        Protocol  IP address                Hostname        Client ID or DUID\n"
            "-------------------------------------------------------------------------------------------------------------------\n"
            " 2026-05-31 15:00:00  52:54:00:fa:12:34  ipv4      192.168.122.42/24         dakota-vm       01:52:54:00:fa:12:34\n"
        )
        mock_run.return_value = mock_proc

        result = luks_unlock.virsh_dhcp_ip("52:54:00:fa:12:34")
        self.assertEqual(result, "192.168.122.42")

        # Verify case insensitivity
        result_caps = luks_unlock.virsh_dhcp_ip("52:54:00:FA:12:34")
        self.assertEqual(result_caps, "192.168.122.42")

    @patch("subprocess.run")
    def test_virsh_dhcp_ip_not_found(self, mock_run):
        mock_proc = MagicMock()
        mock_proc.stdout = (
            " Expiry Time          MAC address        Protocol  IP address                Hostname        Client ID or DUID\n"
            "-------------------------------------------------------------------------------------------------------------------\n"
            " 2026-05-31 15:00:00  52:54:00:fa:12:34  ipv4      192.168.122.42/24         dakota-vm       01:52:54:00:fa:12:34\n"
        )
        mock_run.return_value = mock_proc

        result = luks_unlock.virsh_dhcp_ip("00:11:22:33:44:55")
        self.assertEqual(result, "")

    # ── virsh_send_passphrase Tests ────────────────────────────────────────────

    @patch("time.sleep")  # Patch sleep so tests run instantly
    @patch("subprocess.run")
    def test_virsh_send_passphrase_valid(self, mock_run, mock_sleep):
        luks_unlock.virsh_send_passphrase("myvm", "abc-1")

        # abc-1 translates to KEY_A, KEY_B, KEY_C, KEY_MINUS, KEY_1, followed by KEY_ENTER
        expected_calls = [
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_A"],),
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_B"],),
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_C"],),
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_MINUS"],),
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_1"],),
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_ENTER"],)
        ]

        # Extract only call arguments
        actual_calls = [call[0] for call in mock_run.call_args_list]
        self.assertEqual(actual_calls, expected_calls)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_virsh_send_passphrase_edge_cases(self, mock_run, mock_sleep):
        # Test spaces, underscores, uppercase (skipped) and special chars (skipped)
        luks_unlock.virsh_send_passphrase("myvm", "a_B $")

        # 'a' -> KEY_A
        # '_' -> KEY_MINUS
        # 'B' -> skipped (only lowercase is mapped in key_map)
        # ' ' -> KEY_SPACE
        # '$' -> skipped
        # Always followed by KEY_ENTER
        expected_calls = [
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_A"],),
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_MINUS"],),
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_SPACE"],),
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_ENTER"],)
        ]
        actual_calls = [call[0] for call in mock_run.call_args_list]
        self.assertEqual(actual_calls, expected_calls)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_virsh_send_passphrase_empty(self, mock_run, mock_sleep):
        # Empty passphrase should only send KEY_ENTER
        luks_unlock.virsh_send_passphrase("myvm", "")
        expected_calls = [
            (["virsh", "send-key", "myvm", "--codeset", "linux", "KEY_ENTER"],)
        ]
        actual_calls = [call[0] for call in mock_run.call_args_list]
        self.assertEqual(actual_calls, expected_calls)

    # ── qemu_send_passphrase Tests ────────────────────────────────────────────

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_qemu_send_passphrase_valid(self, mock_run, mock_sleep):
        luks_unlock.qemu_send_passphrase("/tmp/sock", "abc-1")

        # abc-1 translates to keys: a, b, c, minus, 1, followed by ret
        expected_calls = [
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey a\n"),
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey b\n"),
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey c\n"),
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey minus\n"),
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey 1\n"),
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey ret\n")
        ]

        actual_calls = [(call[0][0], call[1].get("input")) for call in mock_run.call_args_list]
        self.assertEqual(actual_calls, expected_calls)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_qemu_send_passphrase_edge_cases(self, mock_run, mock_sleep):
        # Test spaces, underscores, uppercase (skipped) and special chars (skipped)
        luks_unlock.qemu_send_passphrase("/tmp/sock", "a_B $")

        # 'a' -> a
        # '_' -> shift-minus
        # 'B' -> skipped (uppercase not in map)
        # ' ' -> spc
        # '$' -> skipped
        # Always followed by ret
        expected_calls = [
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey a\n"),
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey shift-minus\n"),
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey spc\n"),
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey ret\n")
        ]
        actual_calls = [(call[0][0], call[1].get("input")) for call in mock_run.call_args_list]
        self.assertEqual(actual_calls, expected_calls)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_qemu_send_passphrase_empty(self, mock_run, mock_sleep):
        # Empty passphrase should only send ret
        luks_unlock.qemu_send_passphrase("/tmp/sock", "")
        expected_calls = [
            (["socat", "-", "UNIX-CONNECT:/tmp/sock"], b"sendkey ret\n")
        ]
        actual_calls = [(call[0][0], call[1].get("input")) for call in mock_run.call_args_list]
        self.assertEqual(actual_calls, expected_calls)

    # ── main() Routing Tests ───────────────────────────────────────────────────

    @patch("sys.exit")
    def test_main_no_args(self, mock_exit):
        mock_exit.side_effect = SystemExit(1)
        with patch("sys.argv", ["luks-unlock.py"]):
            with self.assertRaises(SystemExit):
                luks_unlock.main()
            mock_exit.assert_called_once_with(1)

    @patch("sys.exit")
    def test_main_invalid_mode(self, mock_exit):
        mock_exit.side_effect = SystemExit(1)
        with patch("sys.argv", ["luks-unlock.py", "invalid_mode"]):
            with self.assertRaises(SystemExit):
                luks_unlock.main()
            mock_exit.assert_called_once_with(1)

    @patch("sys.exit")
    def test_main_libvirt_insufficient_args(self, mock_exit):
        mock_exit.side_effect = SystemExit(1)
        with patch("sys.argv", ["luks-unlock.py", "libvirt", "vm-name"]):
            with self.assertRaises(SystemExit):
                luks_unlock.main()
            mock_exit.assert_called_once_with(1)

    @patch("sys.exit")
    def test_main_qemu_insufficient_args(self, mock_exit):
        mock_exit.side_effect = SystemExit(1)
        with patch("sys.argv", ["luks-unlock.py", "qemu", "/tmp/sock"]):
            with self.assertRaises(SystemExit):
                luks_unlock.main()
            mock_exit.assert_called_once_with(1)

    @patch("sys.exit")
    @patch("luks_unlock.run_libvirt")
    def test_main_libvirt_success(self, mock_run_libvirt, mock_exit):
        with patch("sys.argv", ["luks-unlock.py", "libvirt", "myvm", "pass123", "52:54:00:fa:12:34"]):
            luks_unlock.main()
            mock_run_libvirt.assert_called_once_with("myvm", "pass123", "52:54:00:fa:12:34")
            mock_exit.assert_not_called()

    @patch("sys.exit")
    @patch("luks_unlock.run_qemu")
    def test_main_qemu_success(self, mock_run_qemu, mock_exit):
        with patch("sys.argv", ["luks-unlock.py", "qemu", "/tmp/sock", "pass123", "/tmp/serial.log"]):
            luks_unlock.main()
            mock_run_qemu.assert_called_once_with("/tmp/sock", "pass123", "/tmp/serial.log")
            mock_exit.assert_not_called()

    @patch("sys.exit")
    def test_main_wait_live_insufficient_args(self, mock_exit):
        mock_exit.side_effect = SystemExit(1)
        with patch("sys.argv", ["luks-unlock.py", "wait-live", "/tmp/sock"]):
            with self.assertRaises(SystemExit):
                luks_unlock.main()
            mock_exit.assert_called_once_with(1)

    @patch("sys.exit")
    @patch("luks_unlock.run_wait_live")
    def test_main_wait_live_success(self, mock_run_wait_live, mock_exit):
        with patch("sys.argv", ["luks-unlock.py", "wait-live", "/tmp/sock", "/tmp/screenshot.ppm"]):
            luks_unlock.main()
            mock_run_wait_live.assert_called_once_with("/tmp/sock", "/tmp/screenshot.ppm")
            mock_exit.assert_not_called()

    @patch("luks_unlock.qemu_screendump")
    @patch("time.sleep")
    @patch("shutil.copy2")
    def test_run_wait_live_success(self, mock_copy, mock_sleep, mock_screendump):
        mock_screendump.side_effect = [
            (0.1, 'a'),
            (2.0, 'b'),
            (2.0, 'b'),
            (2.0, 'b')
        ]
        luks_unlock.run_wait_live("/tmp/sock", "/tmp/screenshot.ppm")
        self.assertEqual(mock_screendump.call_count, 4)
        mock_copy.assert_called_with("/tmp/luks-live-boot-snap.ppm", "/tmp/screenshot.ppm")

    @patch("luks_unlock.qemu_screendump")
    @patch("time.sleep")
    @patch("shutil.copy2")
    def test_run_wait_live_timeout(self, mock_copy, mock_sleep, mock_screendump):
        # Always dark, or never stable
        mock_screendump.return_value = (0.1, 'a')
        with patch("time.time", side_effect=[0, 100, 200, 301]):
            luks_unlock.run_wait_live("/tmp/sock", "/tmp/screenshot.ppm")
        # Should not copy since brightness < threshold
        mock_copy.assert_not_called()

    @patch("luks_unlock.qemu_screendump")
    @patch("time.sleep")
    @patch("shutil.copy2")
    def test_run_wait_live_timeout_with_bright_frame(self, mock_copy, mock_sleep, mock_screendump):
        # Screen is bright but keeps changing hash
        mock_screendump.side_effect = [
            (2.0, 'b'),
            (2.0, 'c'),
            (2.0, 'd')
        ]
        with patch("time.time", side_effect=[0, 100, 200, 301]):
            luks_unlock.run_wait_live("/tmp/sock", "/tmp/screenshot.ppm")
        # Should copy the bright frames
        self.assertTrue(mock_copy.called)


class TestVirshScreenshotSize(unittest.TestCase):
    """virsh_screenshot_size(vm, path) → int"""

    @patch("subprocess.run")
    def test_returns_zero_when_virsh_fails(self, mock_run):
        """Non-zero virsh returncode → 0 regardless of file state."""
        mock_run.return_value = MagicMock(returncode=1)
        result = luks_unlock.virsh_screenshot_size("myvm", "/any/path.png")
        self.assertEqual(result, 0)

    @patch("os.path.getsize")
    @patch("subprocess.run")
    def test_returns_file_size_on_success(self, mock_run, mock_getsize):
        """virsh exits 0 and file exists → real byte count."""
        mock_run.return_value = MagicMock(returncode=0)
        mock_getsize.return_value = 8192
        result = luks_unlock.virsh_screenshot_size("myvm", "/tmp/snap.png")
        self.assertEqual(result, 8192)

    @patch("os.path.getsize")
    @patch("subprocess.run")
    def test_returns_zero_when_file_absent_after_success(self, mock_run, mock_getsize):
        """virsh exits 0 but the screendump file was never written → 0."""
        mock_run.return_value = MagicMock(returncode=0)
        mock_getsize.side_effect = OSError("file not found")
        result = luks_unlock.virsh_screenshot_size("myvm", "/tmp/snap.png")
        self.assertEqual(result, 0)

    @patch("subprocess.run")
    def test_passes_vm_name_to_virsh(self, mock_run):
        """The virsh command must include the requested VM name."""
        mock_run.return_value = MagicMock(returncode=1)
        luks_unlock.virsh_screenshot_size("target-vm-99", "/tmp/x.png")
        cmd = mock_run.call_args[0][0]
        self.assertIn("target-vm-99", cmd)

    @patch("os.path.getsize")
    @patch("subprocess.run")
    def test_zero_size_file_returns_zero(self, mock_run, mock_getsize):
        """virsh exits 0 but the screendump is an empty file → 0."""
        mock_run.return_value = MagicMock(returncode=0)
        mock_getsize.return_value = 0
        result = luks_unlock.virsh_screenshot_size("myvm", "/tmp/snap.png")
        self.assertEqual(result, 0)


def _make_ppm(width: int = 4, height: int = 4, pixel_value: int = 0x80) -> bytes:
    """Return a minimal valid P6 PPM bytestring with uniform pixel colour."""
    header = f"P6\n{width} {height}\n255\n".encode()
    pixels = bytes([pixel_value] * (width * height * 3))
    return header + pixels


class TestQemuScreendump(unittest.TestCase):
    """qemu_screendump(sock, path) → (brightness, md5)

    socat is mocked so tests run without a live QEMU monitor socket.
    The PPM file is either pre-written (happy paths) or absent (error paths).
    """

    def _patch_subprocess_and_sleep(self):
        """Return a context manager stack that silences socat and time.sleep."""
        import contextlib
        return contextlib.ExitStack()

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_returns_minus_one_when_file_absent(self, mock_run, mock_sleep):
        """socat runs but produces no file → (-1, '')."""
        mock_run.return_value = MagicMock()
        brightness, md5 = luks_unlock.qemu_screendump(
            "/fake.sock", "/nonexistent/no_screen.ppm"
        )
        self.assertEqual(brightness, -1)
        self.assertEqual(md5, "")

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_valid_ppm_returns_positive_brightness(self, mock_run, mock_sleep):
        """A well-formed PPM with mid-grey pixels → brightness ≈ 128."""
        ppm = _make_ppm(4, 4, 0x80)
        with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as f:
            f.write(ppm)
            path = f.name
        try:
            mock_run.return_value = MagicMock()
            brightness, md5 = luks_unlock.qemu_screendump("/fake.sock", path)
            self.assertGreater(brightness, 0)
            self.assertEqual(len(md5), 32)
        finally:
            os.unlink(path)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_all_black_ppm_returns_zero_brightness(self, mock_run, mock_sleep):
        """All-zero pixels → brightness 0.0 (Plymouth passphrase-screen heuristic)."""
        ppm = _make_ppm(4, 4, 0x00)
        with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as f:
            f.write(ppm)
            path = f.name
        try:
            mock_run.return_value = MagicMock()
            brightness, _ = luks_unlock.qemu_screendump("/fake.sock", path)
            self.assertEqual(brightness, 0.0)
        finally:
            os.unlink(path)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_all_white_ppm_returns_max_brightness(self, mock_run, mock_sleep):
        """All-white pixels → brightness 255.0 (GDM / active desktop)."""
        ppm = _make_ppm(4, 4, 0xFF)
        with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as f:
            f.write(ppm)
            path = f.name
        try:
            mock_run.return_value = MagicMock()
            brightness, _ = luks_unlock.qemu_screendump("/fake.sock", path)
            self.assertEqual(brightness, 255.0)
        finally:
            os.unlink(path)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_corrupt_ppm_missing_header_sentinel(self, mock_run, mock_sleep):
        """File exists but lacks the '255\\n' sentinel → (-1, '')."""
        with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as f:
            f.write(b"not a ppm file at all")
            path = f.name
        try:
            mock_run.return_value = MagicMock()
            brightness, md5 = luks_unlock.qemu_screendump("/fake.sock", path)
            self.assertEqual(brightness, -1)
            self.assertEqual(md5, "")
        finally:
            os.unlink(path)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_empty_pixel_data_after_header(self, mock_run, mock_sleep):
        """Header present but zero pixels → (-1, '')."""
        with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as f:
            f.write(b"P6\n0 0\n255\n")  # valid header, empty pixel section
            path = f.name
        try:
            mock_run.return_value = MagicMock()
            brightness, md5 = luks_unlock.qemu_screendump("/fake.sock", path)
            self.assertEqual(brightness, -1)
            self.assertEqual(md5, "")
        finally:
            os.unlink(path)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_md5_matches_file_content(self, mock_run, mock_sleep):
        """Returned MD5 must match hashlib.md5 of the raw file bytes."""
        ppm = _make_ppm(8, 8, 0x42)
        with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as f:
            f.write(ppm)
            path = f.name
        try:
            mock_run.return_value = MagicMock()
            _, md5 = luks_unlock.qemu_screendump("/fake.sock", path)
            self.assertEqual(md5, hashlib.md5(ppm).hexdigest())
        finally:
            os.unlink(path)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_two_identical_screendumps_return_same_md5(self, mock_run, mock_sleep):
        """Stability detection requires identical MD5s across polls.
        Two calls with the same file must return the same hash."""
        ppm = _make_ppm(4, 4, 0xAA)
        with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as f:
            f.write(ppm)
            path = f.name
        try:
            mock_run.return_value = MagicMock()
            _, md5_first = luks_unlock.qemu_screendump("/fake.sock", path)
            _, md5_second = luks_unlock.qemu_screendump("/fake.sock", path)
            self.assertEqual(md5_first, md5_second)
        finally:
            os.unlink(path)

    @patch("time.sleep")
    @patch("subprocess.run")
    def test_different_content_returns_different_md5(self, mock_run, mock_sleep):
        """Changed screen content (different pixel values) must yield different hash.
        This is the invariant the Plymouth-stability loop depends on."""
        ppm_a = _make_ppm(4, 4, 0x10)
        ppm_b = _make_ppm(4, 4, 0x20)
        with (
            tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as fa,
            tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as fb,
        ):
            fa.write(ppm_a)
            fb.write(ppm_b)
            path_a, path_b = fa.name, fb.name
        try:
            mock_run.return_value = MagicMock()
            _, md5_a = luks_unlock.qemu_screendump("/fake.sock", path_a)
            _, md5_b = luks_unlock.qemu_screendump("/fake.sock", path_b)
            self.assertNotEqual(md5_a, md5_b)
        finally:
            os.unlink(path_a)
            os.unlink(path_b)


class TestQemuCheckSerialEdgeCases(unittest.TestCase):
    """Additional edge cases for qemu_check_serial not covered in TestLuksUnlock."""

    def _write(self, content: str) -> str:
        f = tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False)
        f.write(content)
        f.close()
        return f.name

    def tearDown(self):
        # Temp files created by _write are cleaned up lazily; OS handles the rest.
        pass

    def test_empty_file_returns_empty(self):
        path = self._write("")
        try:
            self.assertEqual(luks_unlock.qemu_check_serial(path), "")
        finally:
            os.unlink(path)

    def test_emergency_takes_priority_over_plymouth(self):
        """If both markers are present, 'emergency' must win (checked first in code)."""
        path = self._write(
            "Please enter passphrase for disk sda3_crypt:\n"
            "You are in emergency mode!\n"
        )
        try:
            self.assertEqual(luks_unlock.qemu_check_serial(path), "emergency")
        finally:
            os.unlink(path)

    def test_emergency_shell_variant(self):
        path = self._write("You are in emergency shell.")
        try:
            self.assertEqual(luks_unlock.qemu_check_serial(path), "emergency")
        finally:
            os.unlink(path)

    def test_ansi_stripped_for_greetd(self):
        ansi_line = (
            "\x1b[32m  OK  \x1b[0m] Started "
            "\x1b[1mgreetd\x1b[0m.service\n"
        )
        path = self._write(ansi_line)
        try:
            self.assertEqual(luks_unlock.qemu_check_serial(path), "greetd")
        finally:
            os.unlink(path)

    def test_unrelated_content_returns_empty(self):
        path = self._write("[ OK ] Started NetworkManager.service\n")
        try:
            self.assertEqual(luks_unlock.qemu_check_serial(path), "")
        finally:
            os.unlink(path)


class TestVirshSendPassphraseEdgeCases(unittest.TestCase):
    """Additional coverage: all-lowercase letters and all-digits have no warnings."""

    def _collect_warnings(self, passphrase: str) -> str:
        import io
        buf = io.StringIO()
        with (
            patch("subprocess.run", return_value=MagicMock()),
            patch("time.sleep"),
            patch("sys.stderr", buf),
        ):
            luks_unlock.virsh_send_passphrase("vm", passphrase)
        return buf.getvalue()

    def test_all_lowercase_ascii_no_warnings(self):
        import string
        warnings = self._collect_warnings(string.ascii_lowercase)
        self.assertNotIn("WARNING", warnings)

    def test_all_digits_no_warnings(self):
        warnings = self._collect_warnings("0123456789")
        self.assertNotIn("WARNING", warnings)

    def test_uppercase_triggers_warning(self):
        """Uppercase letters are not in the virsh key map → each emits a warning."""
        import io
        buf = io.StringIO()
        with (
            patch("subprocess.run", return_value=MagicMock()),
            patch("time.sleep"),
            patch("sys.stderr", buf),
        ):
            luks_unlock.virsh_send_passphrase("vm", "A")
        self.assertIn("WARNING", buf.getvalue())

    def test_special_chars_trigger_warning(self):
        import io
        buf = io.StringIO()
        with (
            patch("subprocess.run", return_value=MagicMock()),
            patch("time.sleep"),
            patch("sys.stderr", buf),
        ):
            luks_unlock.virsh_send_passphrase("vm", "!@#")
        self.assertIn("WARNING", buf.getvalue())


class TestQemuSendPassphraseEdgeCases(unittest.TestCase):
    """Additional coverage for qemu_send_passphrase."""

    def test_uppercase_triggers_warning(self):
        import io
        buf = io.StringIO()
        with (
            patch("subprocess.run", return_value=MagicMock()),
            patch("time.sleep"),
            patch("sys.stderr", buf),
        ):
            luks_unlock.qemu_send_passphrase("/sock", "Z")
        self.assertIn("WARNING", buf.getvalue())

    def test_underscore_and_minus_differ(self):
        """_ → shift-minus and - → minus must be distinct QEMU key names."""
        sent_minus = []
        sent_under = []

        def capture_minus(cmd, **kw):
            inp = kw.get("input", b"")
            if inp.startswith(b"sendkey "):
                sent_minus.append(inp[len(b"sendkey "):].strip().decode())
            return MagicMock()

        def capture_under(cmd, **kw):
            inp = kw.get("input", b"")
            if inp.startswith(b"sendkey "):
                sent_under.append(inp[len(b"sendkey "):].strip().decode())
            return MagicMock()

        with patch("subprocess.run", side_effect=capture_minus), patch("time.sleep"):
            luks_unlock.qemu_send_passphrase("/s", "-")
        with patch("subprocess.run", side_effect=capture_under), patch("time.sleep"):
            luks_unlock.qemu_send_passphrase("/s", "_")

        # First key (before "ret") must differ
        self.assertNotEqual(sent_minus[0], sent_under[0])


class TestRunLibvirt(unittest.TestCase):
    """run_libvirt(vm, passphrase, mac) — the libvirt-mode state machine.

    Not invoked by any justfile recipe or workflow in this repo (only the
    QEMU-monitor path is wired into CI); these tests are its only coverage.
    """

    @patch("luks_unlock.virsh_dhcp_ip")
    @patch("luks_unlock.virsh_send_passphrase")
    @patch("luks_unlock.virsh_screenshot_size")
    @patch("time.sleep")
    def test_success_sends_passphrase_and_exits_zero(
        self, mock_sleep, mock_size, mock_send, mock_dhcp
    ):
        # First poll: boot content visible (>4096B). Second poll: Plymouth
        # takes over (<=4096B) → passphrase sent. Then DHCP lease appears.
        mock_size.side_effect = [8192, 512]
        mock_dhcp.return_value = "192.168.122.50"
        with patch("time.time", side_effect=[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_libvirt("myvm", "secret", "52:54:00:aa:bb:cc")
        self.assertEqual(cm.exception.code, 0)
        mock_send.assert_called_once_with("myvm", "secret")

    @patch("luks_unlock.virsh_screenshot_size")
    @patch("time.sleep")
    def test_plymouth_never_detected_exits_one(self, mock_sleep, mock_size):
        # Screenshot always small — content never seen, loop runs out the clock.
        mock_size.return_value = 100
        with patch("time.time", side_effect=[0, 301]):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_libvirt("myvm", "secret", "52:54:00:aa:bb:cc")
        self.assertEqual(cm.exception.code, 1)

    @patch("luks_unlock.virsh_dhcp_ip")
    @patch("luks_unlock.virsh_send_passphrase")
    @patch("luks_unlock.virsh_screenshot_size")
    @patch("time.sleep")
    def test_passphrase_sent_but_no_dhcp_lease_exits_two(
        self, mock_sleep, mock_size, mock_send, mock_dhcp
    ):
        mock_size.side_effect = [8192, 512]
        mock_dhcp.return_value = ""
        with patch("time.time", side_effect=[0, 1, 2, 3, 4, 5, 6, 305]):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_libvirt("myvm", "secret", "52:54:00:aa:bb:cc")
        self.assertEqual(cm.exception.code, 2)
        mock_send.assert_called_once_with("myvm", "secret")


class TestRunQemu(unittest.TestCase):
    """run_qemu(monitor_sock, passphrase, serial_log) — the QEMU-monitor state
    machine that `just luks-unlock-qemu` runs for real in CI (test-luks-install.yml).
    Real hardware isn't available here, so every helper it calls is mocked;
    these tests exercise the branch logic that decides success/failure.
    """

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_serial_plymouth_then_greetd_exits_zero(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        # Search loop: serial reports "plymouth" immediately → send passphrase.
        # Post-passphrase loop: serial reports "greetd" → success.
        mock_serial.side_effect = ["plymouth", "greetd"]
        mock_dump.return_value = (1.0, "deadbeef")
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 0)
        mock_send.assert_called_once_with("/tmp/sock", "secret")

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_serial_plymouth_then_gdm_waits_30s_exits_zero(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        mock_serial.side_effect = ["plymouth", "gdm"]
        mock_dump.return_value = (2.0, "cafefeed")
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 0)
        mock_sleep.assert_any_call(30)

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_serial_plymouth_then_initial_setup_exits_zero_without_wait(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        mock_serial.side_effect = ["plymouth", "gnome-initial-setup"]
        mock_dump.return_value = (2.0, "cafefeed")
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 0)
        self.assertFalse(any(c.args == (30,) for c in mock_sleep.call_args_list))

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_serial_plymouth_then_greetd_waits_then_exits_zero(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        mock_serial.side_effect = ["plymouth", "greetd"]
        mock_dump.return_value = (2.0, "cafefeed")
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 0)

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_framebuffer_stability_fallback_detects_plymouth(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        # No serial console at all — search loop must fall back to hash
        # stability: content appears, then two identical hashes in a row.
        mock_serial.return_value = ""
        mock_dump.side_effect = [
            (1.0, "hash1"),   # had_content becomes True
            (1.0, "hash2"),   # stable_count 0 (differs from prev)
            (1.0, "hash2"),   # stable_count 1
            (1.0, "hash2"),   # stable_count 2 -> STABLE_POLLS reached, send passphrase
            (1.0, "hash3"),   # post-passphrase: screen changed
            (1.0, "hash3"),   # same hash again -> 1 stable poll, GNOME_STABLE_POLLS=1
        ]
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        mock_send.assert_called_once_with("/tmp/sock", "secret")
        self.assertIn(cm.exception.code, (0, 2))

    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_plymouth_never_detected_exits_one(self, mock_sleep, mock_serial, mock_dump):
        mock_serial.return_value = ""
        mock_dump.return_value = (-1, "")
        with patch("time.time", side_effect=[0, 301]):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 1)

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_post_passphrase_emergency_shell_exits_two(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        mock_serial.side_effect = ["plymouth", "emergency"]
        mock_dump.return_value = (1.0, "deadbeef")
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 2)

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_post_passphrase_framebuffer_bright_exits_zero(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        # No serial at all post-passphrase — must fall back to brightness +
        # single-stable-poll heuristic (GNOME_STABLE_POLLS=1).
        mock_serial.side_effect = ["plymouth", "", "", ""]
        mock_dump.side_effect = [
            (1.0, "plymouth-hash"),   # inside serial-plymouth branch
            (1.0, "changed-hash"),    # post-passphrase: screen_changed=True
            (2.5, "changed-hash"),    # same hash as prev -> stable, bright
        ]
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 0)

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_post_passphrase_framebuffer_dark_suspects_emergency(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        mock_serial.side_effect = ["plymouth", "", "", ""]
        mock_dump.side_effect = [
            (1.0, "plymouth-hash"),
            (0.2, "changed-hash"),
            (0.2, "changed-hash"),
        ]
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 2)

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_post_passphrase_blank_screen_waits_for_the_greeter(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        # The display is all black between Plymouth and the greeter. An
        # emergency shell shows text, so a blank screen is no verdict.
        mock_serial.side_effect = ["plymouth", "", "", "", "greetd"]
        mock_dump.side_effect = [(1.0, "plymouth-hash")] + [(0.0, "black")] * 5
        with patch("time.time", side_effect=range(0, 20)):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 0)

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_post_passphrase_screen_that_stays_blank_exits_two(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        mock_serial.side_effect = ["plymouth"] + [""] * 30
        mock_dump.side_effect = [(1.0, "plymouth-hash")] + [(0.0, "black")] * 30
        # Post loop: three polls in range, then past the deadline.
        with patch("time.time", side_effect=[0, 1, 2, 3, 4, 5, 305]):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(mock_dump.call_count, 4)

    @patch("shutil.copy2")
    @patch("luks_unlock.qemu_send_passphrase")
    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_post_passphrase_timeout_exits_two(
        self, mock_sleep, mock_serial, mock_dump, mock_send, mock_copy
    ):
        mock_serial.side_effect = ["plymouth"] + [""] * 30
        mock_dump.return_value = (1.0, "same-hash")
        # Search loop: t=0 (deadline=300), t=1 breaks on plymouth.
        # Post loop: deadline = t + 300; feed one in-range tick then jump past it.
        with patch("time.time", side_effect=[0, 1, 2, 305]):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 2)

    @patch("luks_unlock.qemu_screendump")
    @patch("luks_unlock.qemu_check_serial")
    @patch("time.sleep")
    def test_negative_brightness_resets_stability_and_continues(
        self, mock_sleep, mock_serial, mock_dump
    ):
        """A failed screendump (-1 brightness) must not crash and must reset
        stable_count rather than being treated as a valid frame."""
        mock_serial.return_value = ""
        mock_dump.side_effect = [(-1, ""), (-1, ""), (1.0, "h")]
        with patch("time.time", side_effect=[0, 1, 2, 301]):
            with self.assertRaises(SystemExit) as cm:
                luks_unlock.run_qemu("/tmp/sock", "secret", "/tmp/serial.log")
        self.assertEqual(cm.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
