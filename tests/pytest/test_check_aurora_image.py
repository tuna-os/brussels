"""scripts/check-aurora-image.py against a small made-up OCI layout."""

import hashlib
import importlib.util
import io
import json
import pathlib
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("check_image", ROOT / "scripts/check-aurora-image.py")
check_image = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_image)

K = "usr/lib/modules/7.0.0-aurora"
FRONT = "usr/libexec/tunaos/aurora-bootbin"
UNITS = "usr/lib/systemd/system"
# Only the functions of Aurora's updater that the check calls.
BOOTCHAIN = """
from datetime import datetime
UBOOT_MINIMUMS = (((1, 0), '20261220000000', 'e03891d1'),)
def aura_tag(image):
    return image[len(b'aura '):].decode() if image.startswith(b'aura ') else None
def aura_release(version, aura=False):
    return tuple(map(int, version.split('.'))) if version else None
def uboot_source(uboot):
    if not uboot.startswith(b'u-boot '):
        return None
    return datetime.strptime(uboot[len(b'u-boot '):].decode(), '%Y%m%d%H%M%S'), None
"""
BODIES = {
    f"{K}/config": "CONFIG_ARCH_APPLE=y\nCONFIG_ARM64_CTXR_EXECMEM=y\n",
    "usr/libexec/aurora/bootchain.py": BOOTCHAIN,
    "usr/lib/aurora-boot/aura.bin": "aura 1.0",
    "usr/lib/aurora-boot/u-boot-nodtb.bin": "u-boot 20261223000000",
    "etc/sysconfig/update-aura": f"PATH=/{FRONT}:$PATH\n",
    f"{UNITS}/aurora-stage2-commit.service.d/50-tunaos-bootbin.conf": f"ExecStartPost=/{FRONT}/refresh\n",
}
LINKS = {f"{K}/dtb": "dtbs", "usr/sbin": "bin"}
FILES = [
    f"{K}/vmlinuz", f"{K}/dtbs/apple/t8103-j274.dtb", f"{K}/kernel/nvme-apple.ko.zst",
    f"{K}/kernel/appledrm.ko.zst", f"{K}/initramfs.img",
    "usr/lib/aarch64-linux-gnu/GL/default/lib/libvulkan_aurora.so",
    "usr/lib/aarch64-linux-gnu/GL/default/lib/dri/apple_dri.so",
    "usr/lib/aarch64-linux-gnu/GL/default/lib/vulkan/icd.d/aurora_icd.aarch64.json",
    "usr/lib/aurora-boot/aura.bin", "usr/lib/aurora-boot/u-boot-nodtb.bin",
    *check_image.UPDATER, *(f"usr/bin/{command}" for command in check_image.COMMANDS),
    f"{K}/dtb-abi", "usr/libexec/aurora/aurora-load-vendor-firmware",
    "usr/lib/modprobe.d/aurora-blacklist.conf", "usr/lib/bootc/kargs.d/10-aurora.toml",
]
INITRAMFS = [
    "nvme-apple.ko", "appledrm.ko", "dockchannel-hid.ko", "spi-hid-apple-of.ko",
    "aurora-load-vendor-firmware", "aurora-blacklist.conf", "aurora-firmware-initrd.service",
]


def layout(root, names, bodies, links):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for name in dict.fromkeys(names + [f"{K}/config"]):
            body = bodies.get(name, "").encode()
            info = tarfile.TarInfo("./" + name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
        for name, target in links.items():
            info = tarfile.TarInfo("./" + name)
            info.type, info.linkname = tarfile.SYMTYPE, target
            tar.addfile(info)

    def put(body):
        digest = hashlib.sha256(body).hexdigest()
        (root / "blobs/sha256").mkdir(parents=True, exist_ok=True)
        (root / "blobs/sha256" / digest).write_bytes(body)
        return {"digest": "sha256:" + digest}

    manifest = put(json.dumps({"layers": [put(data.getvalue())]}).encode())
    (root / "index.json").write_text(json.dumps({"manifests": [manifest]}))


class CheckImage(unittest.TestCase):
    def errors(self, names, initramfs=INITRAMFS, bodies={}, links=LINKS):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp) / "image"
            scratch = pathlib.Path(temp) / "scratch"
            scratch.mkdir(parents=True)
            layout(root, names, BODIES | bodies, links)
            image = check_image.read_image(check_image.image_layers(root), scratch)
            return check_image.check(*image, lister=lambda _: initramfs)

    def test_complete(self):
        self.assertEqual(self.errors(FILES), [])

    def test_each_missing_part_is_reported(self):
        for name in FILES:
            with self.subTest(name):
                self.assertTrue(self.errors([f for f in FILES if f != name]))

    def test_each_missing_link_is_reported(self):
        for name in LINKS:
            with self.subTest(name):
                rest = {k: v for k, v in LINKS.items() if k != name}
                self.assertTrue(self.errors(FILES, links=rest))

    def test_wrong_contents_are_reported(self):
        cases = {
            "no CTXR_EXECMEM": (f"{K}/config", "CONFIG_ARCH_APPLE=y\n"),
            "unversioned aura": ("usr/lib/aurora-boot/aura.bin", "m1n1"),
            "U-Boot of unknown source": ("usr/lib/aurora-boot/u-boot-nodtb.bin", "U-Boot"),
            "U-Boot older than aura needs": ("usr/lib/aurora-boot/u-boot-nodtb.bin", "u-boot 20261201000000"),
            "front not on PATH": ("etc/sysconfig/update-aura", "# PATH=\n"),
            "no refresh at boot": (f"{UNITS}/aurora-stage2-commit.service.d/50-tunaos-bootbin.conf", "[Service]\n"),
        }
        for label, (name, body) in cases.items():
            with self.subTest(label):
                self.assertEqual(len(self.errors(FILES, bodies={name: body})), 1)

    def test_initramfs_without_the_disk_driver(self):
        self.assertIn("nvme-apple.ko is not in the initramfs", self.errors(FILES, INITRAMFS[1:]))


def tar_layer(path, entries):
    """A layer tar holding the given names, each with its body; names are written as ./NAME.

    A body that is a (tar type, target) pair makes a link or a directory.
    """
    with tarfile.open(path, "w") as tar:
        for name, body in entries:
            info = tarfile.TarInfo("./" + name)
            if isinstance(body, tuple):
                info.type, target = body
                info.linkname = "./" + target if info.type == tarfile.LNKTYPE else target
                tar.addfile(info)
                continue
            data = body.encode()
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


class Whiteouts(unittest.TestCase):
    BOOT = "usr/lib/aurora-boot"

    def read(self, *layers):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            scratch = root / "scratch"
            scratch.mkdir()
            paths = [tar_layer(root / f"l{i}.tar", entries) for i, entries in enumerate(layers)]
            paths, links, kept = check_image.read_image(paths, scratch)
            return sorted(paths), links, {name: target.read_text() for name, target in kept.items()}

    def lower(self):
        return [(f"{self.BOOT}/aura.bin", "aura 1.0"), (f"{self.BOOT}/u-boot-nodtb.bin", "u-boot 1")]

    def test_opaque_whiteout_hides_lower_entries_and_keeps_its_own(self):
        # The marker comes after the entry its own layer adds.
        upper = [(f"{self.BOOT}/new", ""), (f"{self.BOOT}/.wh..wh..opq", "")]
        paths, _, kept = self.read(self.lower(), upper)
        self.assertEqual(paths, [f"{self.BOOT}/new"])
        self.assertEqual(kept, {})

    def test_opaque_whiteout_keeps_what_is_outside_its_directory(self):
        upper = [(f"{self.BOOT}/.wh..wh..opq", ""), (f"{self.BOOT}/new", "")]
        paths, _, _ = self.read(self.lower() + [("usr/lib/aurora-boot-other/x", "")], upper)
        self.assertEqual(paths, ["usr/lib/aurora-boot-other/x", f"{self.BOOT}/new"])

    def test_whiteout_drops_the_file_from_kept(self):
        paths, _, kept = self.read(self.lower(), [(f"{self.BOOT}/.wh.aura.bin", "")])
        self.assertEqual(paths, [f"{self.BOOT}/u-boot-nodtb.bin"])
        self.assertEqual(kept, {f"{self.BOOT}/u-boot-nodtb.bin": "u-boot 1"})

    def test_whiteout_of_a_directory_drops_its_files_from_kept(self):
        paths, _, kept = self.read(self.lower(), [("usr/lib/.wh.aurora-boot", "")])
        self.assertEqual(paths, [])
        self.assertEqual(kept, {})

    def test_whiteout_drops_symlinks_under_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            scratch = root / "scratch"
            scratch.mkdir()
            lower = root / "l0.tar"
            with tarfile.open(lower, "w") as tar:
                info = tarfile.TarInfo(f"./{self.BOOT}/link")
                info.type, info.linkname = tarfile.SYMTYPE, "aura.bin"
                tar.addfile(info)
            upper = tar_layer(root / "l1.tar", [(f"{self.BOOT}/.wh..wh..opq", "")])
            paths, links, _ = check_image.read_image([lower, upper], scratch)
            self.assertEqual((paths, links), (set(), {}))

    def test_a_later_layer_can_add_a_path_back(self):
        layers = [
            self.lower(),
            [(f"{self.BOOT}/.wh.aura.bin", "")],
            [(f"{self.BOOT}/aura.bin", "aura 2.0")],
        ]
        paths, _, kept = self.read(*layers)
        self.assertEqual(paths, [f"{self.BOOT}/aura.bin", f"{self.BOOT}/u-boot-nodtb.bin"])
        self.assertEqual(kept, {
            f"{self.BOOT}/aura.bin": "aura 2.0",
            f"{self.BOOT}/u-boot-nodtb.bin": "u-boot 1",
        })

    def test_a_layer_keeps_what_it_adds_before_its_whiteout(self):
        upper = [(f"{self.BOOT}/aura.bin", "aura 2.0"), (f"{self.BOOT}/.wh.aura.bin", "")]
        _, _, kept = self.read(self.lower(), upper)
        self.assertEqual(kept[f"{self.BOOT}/aura.bin"], "aura 2.0")

    def test_a_symlink_over_a_file_drops_it_from_kept(self):
        upper = [(f"{self.BOOT}/aura.bin", (tarfile.SYMTYPE, "gone"))]
        _, links, kept = self.read(self.lower(), upper)
        self.assertEqual(links, {f"{self.BOOT}/aura.bin": "gone"})
        self.assertEqual(kept, {f"{self.BOOT}/u-boot-nodtb.bin": "u-boot 1"})

    def test_a_hardlink_is_kept_with_its_target_content(self):
        upper = [("usr/lib/x", "new"), (f"{self.BOOT}/aura.bin", (tarfile.LNKTYPE, "usr/lib/x"))]
        for label, layers in (("alone", [upper]), ("over a file", [self.lower(), upper])):
            with self.subTest(label):
                _, _, kept = self.read(*layers)
                self.assertEqual(kept.get(f"{self.BOOT}/aura.bin"), "new")

    def test_a_file_over_a_directory_drops_what_is_below_it(self):
        lower = self.lower() + [
            (self.BOOT, (tarfile.DIRTYPE, "")),
            (f"{self.BOOT}/link", (tarfile.SYMTYPE, "aura.bin")),
            (f"{self.BOOT}-other", ""),
        ]
        paths, links, kept = self.read(lower, [(self.BOOT, "")])
        self.assertEqual(paths, [self.BOOT, f"{self.BOOT}-other"])
        self.assertEqual((links, kept), ({}, {}))

    def test_a_file_over_a_directory_without_its_own_entry(self):
        paths, _, kept = self.read(self.lower(), [("usr/lib", "")])
        self.assertEqual(paths, ["usr/lib"])
        self.assertEqual(kept, {})

    def test_a_directory_over_a_directory_keeps_what_is_below_it(self):
        paths, _, kept = self.read(self.lower(), [(self.BOOT, (tarfile.DIRTYPE, ""))])
        self.assertIn(f"{self.BOOT}/aura.bin", paths)
        self.assertIn(f"{self.BOOT}/aura.bin", kept)


if __name__ == "__main__":
    unittest.main()
