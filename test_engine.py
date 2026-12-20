import unittest, tempfile, pathlib, subprocess, sys, json
from unittest.mock import patch
import engine as e


def config(**kw):
    p = dict(
        user="alex",
        password="dummy-pass123",
        host="arch",
        zone="UTC",
        keyboard="us",
        locale="en_US",
        label=e.DEMO,
        confirm="/dev/vda",
        desktop=0,
        browser="Firefox",
        kernel="linux",
        fs="ext4",
        apps=[False] * 12,
        extra="btop",
    )
    p.update(kw)
    return p


class Tests(unittest.TestCase):
    def test_browser_plans(self):
        for name in ("Zen", "Helium"):
            summary, packages, _ = e.plan(config(browser=name))
            self.assertIn(name + " (AppImage", summary)
            self.assertIn("fuse2", packages)
            self.assertNotIn(name.lower(), packages)
        with self.assertRaises(ValueError):
            e.plan(config(browser="unknown"))

    def test_browser_asset_validation(self):
        for name, file in (
            ("Zen", "zen-x86_64.AppImage"),
            ("Helium", "helium-1.0-x86_64.AppImage"),
        ):
            repo = e.BROWSERS[name][0]
            url = f"https://github.com/{repo}/releases/download/v1/{file}"
            asset = dict(
                name=file,
                size=1024,
                digest="sha256:" + "a" * 64,
                browser_download_url=url,
            )
            release = dict(tag_name="v1", assets=[asset])
            self.assertEqual(e.appimage_asset(name, release)[0], url)
            for change in (
                dict(name="arm64.AppImage"),
                dict(digest=None),
                dict(browser_download_url="https://example.org/file"),
            ):
                with self.assertRaises(ValueError):
                    e.appimage_asset(name, dict(release, assets=[asset | change]))

    def test_browser_download_failure_stops_install(self):
        with patch.object(e, "guard"), patch.object(
            e.shutil, "which", return_value=True
        ), patch.object(e, "online", return_value=True), patch.object(
            e, "report"
        ), patch.object(
            e, "LOG", e.os.devnull
        ), patch.object(
            e, "fetch_browser", side_effect=ValueError("digest failed")
        ), patch.object(
            e.sp, "run"
        ) as run:
            with self.assertRaisesRegex(ValueError, "digest failed"):
                e.install(config(browser="Zen"))
            run.assert_not_called()

    def test_browser_menu(self):
        with tempfile.TemporaryDirectory() as d, patch.object(
            e, "TARGET", pathlib.Path(d)
        ):
            src = e.TARGET / "example"
            src.write_bytes(b"sample")
            for name in e.BROWSERS:
                e.add_browser(name, src)
                self.assertEqual(
                    (e.TARGET / "usr/local/bin" / name.lower()).read_bytes(), b"sample"
                )
                entry = (
                    e.TARGET
                    / "usr/share/applications"
                    / f"archsetup-{name.lower()}.desktop"
                )
                self.assertIn(
                    "Exec=/usr/local/bin/" + name.lower() + " %U", entry.read_text()
                )

    def test_all(self):
        for desktop in range(5):
            for kernel in ["linux", "linux-lts", "linux-zen", "linux-hardened"]:
                for fs in ["ext4", "btrfs", "xfs"]:
                    summary, pkgs, dm = e.plan(
                        config(desktop=desktop, kernel=kernel, fs=fs)
                    )
                    self.assertTrue({"btop", "firefox", kernel} <= set(pkgs))
                    self.assertNotIn("dummy-pass", summary)
                    self.assertEqual(dm, ["sddm", "gdm", "sddm", "sddm", ""][desktop])

    def test_minimal(self):
        _, pkgs, _ = e.plan(config(desktop=4, browser="None", extra=""))
        self.assertFalse(
            {"slint", "mesa", "firefox", "plasma-meta", "sddm", "gdm"} & set(pkgs)
        )

    def test_invalid(self):
        for arg in [
            dict(user="root"),
            dict(zone="../etc"),
            dict(host="x\n"),
            dict(extra="-S"),
            dict(extra="vim;id"),
            dict(password="a"),
            dict(fs="tmp"),
            dict(desktop=-1),
        ]:
            with self.assertRaises(ValueError):
                e.plan(config(**arg))

    def test_disks(self):
        d = dict(
            path="/dev/nvme0n1", size=64 * 1024**3, type="disk", mountpoints=[None]
        )
        self.assertTrue(e.eligible(d))
        for kw in [
            dict(children=[1]),
            dict(ro=True),
            dict(rm=True),
            dict(fstype="ext4"),
            dict(tran="usb"),
            dict(mountpoints=["/"]),
            dict(pttype="gpt"),
            dict(size=1),
        ]:
            self.assertFalse(e.eligible(d | kw))

    def test_minimum_capacity(self):
        limit = 10 * 1024**3
        disk = dict(path="/dev/vda", type="disk", mountpoints=[None])
        self.assertTrue(e.eligible(dict(disk, size=limit)))
        self.assertFalse(e.eligible(dict(disk, size=limit - 1)))
        for swap in ("None", "ZRAM"):
            e.plan(config(label=e.DEMO.replace("64", "10"), swap=swap))
        with self.assertRaises(ValueError):
            e.plan(config(label=e.DEMO.replace("64", "9")))
        for sector in (512, 4096):
            unit = 1048576 // sector
            t = dict(
                label="gpt",
                device="/dev/sda",
                unit="sectors",
                sectorsize=sector,
                firstlba=unit,
                partitions=[dict(node="/dev/sda1", start=unit, size=unit)],
                lastlba=2 * unit + limit // sector - 1,
            )
            self.assertEqual(e.free_tail(t)[0], 10)
            t["lastlba"] -= 1
            with self.assertRaises(ValueError):
                e.free_tail(t)

    def test_activity_filter(self):
        secrets = ("test-secret", "test-key")
        clean = e.clean_activity
        self.assertEqual(clean("> chpasswd", secrets), "")
        self.assertEqual(clean("https://mirror/a", secrets), "")
        self.assertEqual(
            clean("\x1b[32mBuilding\x1b[0m test-secret test-key", secrets),
            "Building [redacted] [redacted]",
        )
        self.assertNotIn(
            "token", clean("failed https://example.com/?token=abc", secrets)
        )

    def test_activity_live(self):
        import threading

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            e, "LOG", tmp + "/log"
        ), patch.object(e, "TARGET", pathlib.Path(tmp)):
            log = pathlib.Path(e.LOG)
            log.write_text("Old installation\n")
            part = e.TARGET / "var/cache/pacman/pkg/download-test/core.pkg.tar.zst.part"
            part.parent.mkdir(parents=True)
            part.write_bytes(bytes(1048576))
            updates = []
            received = threading.Event()

            def record(key, value):
                updates.append((key, value))
                if key == "tick":
                    received.set()

            with patch.object(e, "report", side_effect=record), e.live_output(config()):
                with log.open("a") as out:
                    out.write("Building compositor\rtest partial")
                self.assertTrue(received.wait(3))
                self.assertIn(("log", "Building compositor"), updates)
                self.assertTrue(any("1.0 MiB" in v for k, v in updates))
                with log.open("a") as out:
                    out.write(" line\n-1|example\n")
            self.assertIn(("log", "test partial line"), updates)
            self.assertIn(("log", "-1|example"), updates)
            self.assertNotIn(("log", "Old installation"), updates)

    def test_guard(self):
        with patch.object(e.os, "geteuid", return_value=1000), patch.object(
            e.sp, "run"
        ) as run:
            with self.assertRaises(ValueError):
                e.install(config())
            run.assert_not_called()

    def test_simulation(self):
        output = subprocess.check_output(
            [sys.executable, "-I", "engine.py", "simulate"],
            input=json.dumps(config()),
            text=True,
        )
        self.assertIn("100|", output)
        self.assertNotIn("dummy-pass", output)

    def release_info(self, version="7.15.9"):
        name = f"luma-{version}-arch-x86_64.tar.zst"
        return dict(
            tag_name="v" + version,
            assets=[
                dict(
                    name=name,
                    state="uploaded",
                    size=3,
                    digest="sha256:" + "a" * 64,
                    browser_download_url=f"https://github.com/{e.LUMA_REPO}/releases/download/v{version}/{name}",
                )
            ],
        )

    def test_latest_is_dynamic(self):
        for version in ("1.2.3", "2.0.0"):
            with patch.object(
                e, "out", return_value=json.dumps(self.release_info(version))
            ) as out, patch.object(
                e.sp, "run", return_value=subprocess.CompletedProcess([], 0)
            ) as run, patch.object(
                e, "unpack_binary", return_value="binary"
            ), patch.object(
                e, "report"
            ), patch.object(
                pathlib.Path, "unlink"
            ):
                self.assertEqual(e.fetch_luma(pathlib.Path("/tmp"), None), "binary")
                self.assertEqual(out.call_args.args[-1], e.LUMA_LATEST)
                self.assertIn(
                    self.release_info(version)["assets"][0]["browser_download_url"],
                    run.call_args.args[0],
                )

    def test_unavailable_binary(self):
        for release in [
            dict(assets=[]),
            dict(draft=True),
            dict(prerelease=True),
            self.release_info(),
        ]:
            with patch.object(e, "out", return_value=json.dumps(release)), patch.object(
                e, "report"
            ), patch.object(
                e.sp, "run", return_value=subprocess.CompletedProcess([], 22)
            ), patch.object(
                e, "fetch_luma_source", return_value="source"
            ):
                with tempfile.TemporaryDirectory() as d:
                    self.assertEqual(e.fetch_luma(pathlib.Path(d), None), "source")

    def test_integrity_failure_never_falls_back(self):
        with tempfile.TemporaryDirectory() as d, patch.object(
            e, "out", return_value=json.dumps(self.release_info())
        ), patch.object(e, "report"), patch.object(
            e.sp, "run", return_value=subprocess.CompletedProcess([], 0)
        ), patch.object(
            e, "fetch_luma_source"
        ) as fallback:
            (pathlib.Path(d) / "luma.tar.zst").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                e.fetch_luma(pathlib.Path(d), None)
            fallback.assert_not_called()

    def test_unpack_release(self):
        import tarfile, hashlib, io

        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            a = self.release_info()["assets"][0]
            prefix = a["name"][:-8]
            with tarfile.open(root / "stage.tar", "w") as tar:
                for name in [
                    "stage/bin/luma-desktop",
                    "stage/bin/luma-compositor",
                    "stage/bin/luma-cast.so",
                    "stage/bin/luma-file-chooser",
                    "desktop/luma.desktop",
                    "scripts/install-session.sh",
                    "scripts/install-gtk-layout.sh",
                    "scripts/install-file-portal.sh",
                    "runtime.txt",
                ]:
                    f = tarfile.TarInfo(prefix + "/" + name)
                    f.size = 4
                    tar.addfile(f, io.BytesIO(b"sddm"))
            file = root / a["name"]
            subprocess.run(
                ["zstd", "-q", str(root / "stage.tar"), "-o", str(file)], check=True
            )
            a.update(
                size=file.stat().st_size,
                digest="sha256:" + hashlib.sha256(file.read_bytes()).hexdigest(),
            )
            self.assertEqual(e.unpack_binary(file, root, a), (root / prefix, ["sddm"]))

    def test_luma_plan_offline(self):
        with patch.object(e, "fetch_luma") as fetch:
            summary, packages, dm = e.plan(config(desktop=3))
            self.assertIn("GitHub", summary)
            self.assertIn("sddm", packages)
            self.assertEqual(dm, "sddm")
            fetch.assert_not_called()

    @patch.object(e, "out", return_value='{"assets":[]}')
    def test_luma_download_failure_before_partitioning(self, _out):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            e, "guard"
        ), patch.object(e, "online", return_value=True), patch.object(
            e.shutil, "which", return_value=True
        ), patch.object(
            e, "LOG", tmp + "/log"
        ), patch.object(
            e, "report"
        ), patch.object(
            e.sp, "run"
        ) as run:
            run.return_value.returncode = 22
            with self.assertRaisesRegex(ValueError, "curl"):
                e.install(config(desktop=3))
            run.assert_called_once()
            self.assertIn(e.LUMA_URL, run.call_args.args[0])

    def test_luma_archive_rejects_traversal(self):
        import tarfile

        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp)
            archive = directory / "test.tar.gz"
            with tarfile.open(archive, "w:gz") as src:
                src.addfile(tarfile.TarInfo("luma-engine-main/../escape"))
            with self.assertRaisesRegex(ValueError, "archive entry"):
                e.unpack_luma(archive, directory)
            self.assertFalse((directory / "escape").exists())

    def test_binary_install(self):
        self.test_luma_install_session(True)

    def test_luma_install_session(self, binary=False):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            e, "TARGET", pathlib.Path(tmp)
        ), patch.object(e, "report"):
            src = e.TARGET / ("luma-1.2.3-arch-x86_64" if binary else "source")
            if binary:
                (src / "stage").mkdir(parents=True)
            (src / "desktop").mkdir(parents=True)
            (e.TARGET / "var/tmp").mkdir(parents=True)
            entry = src / "desktop/luma.desktop"
            command = "usr/local/lib/luma-test/bin/luma-compositor"
            entry.write_text("TryExec=/" + command + "\n")
            calls = []

            def ch(*args):
                calls.append(args)
                if args[0] == "runuser":
                    self.assertEqual(args[2], "alex")
                    script = args[args.index("-euc") + 1]
                    self.assertEqual(
                        "bash scripts/build-session.sh" in script, not binary
                    )
                    subprocess.run(["bash", "-n"], input=script, text=True, check=True)
                if args[0] == "env":
                    self.assertTrue(args[-2].endswith("/scripts/install-session.sh"))
                    dest = e.TARGET / "usr/share/wayland-sessions/luma.desktop"
                    dest.parent.mkdir(parents=True)
                    dest.write_bytes(entry.read_bytes())
                    app = e.TARGET / command
                    app.parent.mkdir(parents=True)
                    app.touch(mode=0o755)

            e.install_luma(src, "alex", ch)
            self.assertEqual(
                [x[0] for x in calls],
                ([] if binary else ["install"]) + ["runuser", "env", "systemctl"],
            )
            self.assertFalse(list((e.TARGET / "var/tmp").iterdir()))
            with self.assertRaisesRegex(RuntimeError, "compile"):
                e.install_luma(
                    src,
                    "alex",
                    lambda *a: (
                        (_ for _ in ()).throw(RuntimeError("compile"))
                        if a[0] == "runuser"
                        else None
                    ),
                )
            self.assertFalse(list((e.TARGET / "var/tmp").iterdir()))

    def test_mock_luma_install(self):
        with patch.object(
            e, "fetch_luma", return_value=("src", ["cmake", "rust", "sddm"])
        ), patch.object(e, "install_luma") as build:
            self.test_mock_install(3)
            build.assert_called_once()

    def test_ranked(self):
        with patch.object(
            e, "probe_mirror", side_effect=lambda url: 1 if "fast.test" in url else 3
        ):
            result = e.ranked_mirrors(
                "Server = https://slow.test/$repo/os/$arch\nServer = https://fast.test/$repo/os/$arch"
            )
        self.assertIn("fast.test", result[0])
        self.assertIn("https://slow.test/$repo/os/$arch", result)

    def test_config(self):
        with tempfile.TemporaryDirectory() as t, patch.object(
            pathlib.Path,
            "read_text",
            return_value="[options]\nParallelDownloads = 1\nSigLevel = Required\n[core]\nInclude = /etc/pacman.d/mirrorlist\n",
        ):
            cfg = e.mirror_config(t, ["https://fast.test/$repo/os/$arch"])
            with open(cfg[1]) as f:
                text = f.read()
            self.assertIn("SigLevel = Required", text)
            self.assertIn("Server = https://fast.test/$repo/os/$arch", text)
            self.assertEqual(text.count("ParallelDownloads"), 1)

    def test_retry_reason(self):
        self.assertIsInstance(
            e.package_error(
                "error: failed retrieving file 'llvm' : Operation too slow\n==> ERROR: Failed to install packages to new root"
            ),
            e.DownloadFailure,
        )
        self.assertNotIsInstance(
            e.package_error("error: invalid signature"), e.DownloadFailure
        )

    def test_stop_after_timeout(self):
        from io import StringIO

        mirrors = ["a", "b", "c"]
        calls = []

        def op(cfg):
            calls.append(mirrors[0])
            raise e.DownloadFailure("timeout")

        with patch.object(e, "mirror_config", return_value=[]), patch.object(
            e.time, "sleep"
        ), patch.object(e, "report"), patch.object(sys, "stdin", StringIO("stop\n")):
            with self.assertRaisesRegex(ValueError, "Stopped"):
                e.with_retries("", mirrors, op, 25)
        self.assertEqual(calls, ["a", "b", "c"])

    def test_manual_retry_no_reformat(self):
        from io import StringIO

        with patch.object(e.time, "sleep"), patch.object(
            sys, "stdin", StringIO("retry\n")
        ):
            self.test_mock_install(failures=3)

    def test_mock_install(self, desktop=0, failures=0):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            e, "guard"
        ) as guard, patch.object(e, "online", return_value=True), patch.object(
            e.shutil, "which", return_value=True
        ), patch.object(
            e, "report"
        ), patch.object(
            e, "out", side_effect=["vda", "vda", "fstab", "UUID"]
        ), patch.object(
            e, "TARGET", pathlib.Path(tmp)
        ), patch.object(
            e, "LOG", tmp + "/log"
        ), patch.object(
            e.sp, "run"
        ) as run:

            attempts = []

            def fake(argv, **kwargs):
                if argv[0] == "pacstrap":
                    attempts.append(argv)
                    if len(attempts) <= failures:
                        kwargs["stdout"].write(
                            "error: failed retrieving file abcd: Operation too slow\n"
                        )
                        kwargs["stdout"].flush()
                        return subprocess.CompletedProcess(argv, 1)
                if "bootctl" in argv:
                    for f in [
                        "boot/EFI/BOOT/BOOTX64.EFI",
                        "boot/vmlinuz-linux",
                        "boot/initramfs-linux.img",
                    ]:
                        path = e.TARGET / f
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.touch()
                return subprocess.CompletedProcess(argv, 0)

            run.side_effect = fake
            with patch.object(
                e, "mirror_config", return_value=["-C", "/tmp/mock.conf"]
            ):
                e.install(config(desktop=desktop))
            for call in run.call_args_list:
                cmd = call.args[0]
                if cmd[0] == "pacman":
                    self.assertEqual(cmd[1:3], ("--config", "/tmp/mock.conf"))
                if cmd[0] == "pacstrap":
                    self.assertEqual(cmd[2:4], ("-C", "/tmp/mock.conf"))
            if desktop == 3:
                calls = [c.args[0] for c in run.call_args_list]
                for cmd in ("pacstrap", "pacman"):
                    packages = next(a for a in calls if a[0] == cmd and "cmake" in a)
                    self.assertIn("rust", packages)
                    self.assertEqual(packages.count("sddm"), 1)
                self.assertIn(
                    ("arch-chroot", "/mnt", "systemctl", "enable", "sddm"), calls
                )
            self.assertEqual(len(attempts), failures + 1)
            self.assertEqual(
                sum(c.args[0][0] == "mkfs.ext4" for c in run.call_args_list), 1
            )
            self.assertEqual(guard.call_count, 3)
            self.assertTrue((e.TARGET / "boot/loader/entries/arch.conf").exists())
            self.assertNotIn("dummy-pass", (e.TARGET / "log").read_text())
            self.assertEqual(run.call_args.args[0], ("umount", "-R", "/mnt"))

    def test_password_first_char(self):
        for secret in ("x", "", "abc:def12345", "bad\npassword"):
            with self.assertRaises(ValueError):
                e.plan(config(password=secret))

    def test_zram_and_profiles(self):
        p = config(
            swap="ZRAM",
            profile="Developer",
            graphics="AMD",
            tools=True,
            ssh=True,
            shell="fish",
            bluetooth=True,
            firewall=True,
        )
        self.assertTrue(
            {
                "ufw",
                "openssh",
                "bluez",
                "open-vm-tools",
                "docker",
                "fish",
                "vulkan-radeon",
                "zram-generator",
            }
            <= set(e.plan(p)[1])
        )
        self.assertNotIn("swap", e.layout(p)[1])

    def test_encryption(self):
        p = config(crypto=True, unlock="unlock-private!", swap="ZRAM")
        text, packages, _ = e.plan(p)
        self.assertNotIn(p["unlock"], text)
        self.assertIn("cryptsetup", packages)
        for kw in [dict(swap="2 GiB"), dict(split=True), dict(unlock="short")]:
            with self.assertRaises(ValueError):
                e.plan(p | kw)

    def test_invalid_layout(self):
        for kw in [
            dict(bios=True, loader="systemd-boot"),
            dict(swap="10"),
            dict(alongside=True),
            dict(split=True, root_size="62", home_fs="ext4"),
            dict(split=True, root_size="4", home_fs="xfs"),
            dict(split=True, root_size="30", home_fs="/etc"),
        ]:
            with self.assertRaises(ValueError):
                e.plan(config(**kw))

    def test_nvme(self):
        p = config(
            label="/dev/nvme0n1 64 GiB blank TEST",
            bios=True,
            split=True,
            root_size="32",
            home_fs="xfs",
            swap="2 GiB",
        )
        loader, dev, _, _ = e.layout(p)
        self.assertEqual(loader, "GRUB")
        self.assertEqual(dev["home"], "/dev/nvme0n1p5")

    def test_gpt_tail_guard(self):
        t = dict(
            label="gpt",
            device="/dev/sda",
            sectorsize=512,
            unit="sectors",
            firstlba=2048,
            lastlba=200000000,
            partitions=[dict(node="/dev/sda1", start=2048, size=3000000)],
        )
        cap, tag = e.free_tail(t)
        self.assertGreater(cap, 32)
        self.assertNotEqual(tag, e.free_tail(t | dict(id="new"))[1])
        for bad in [
            dict(lastlba=8000000),
            dict(label="dos"),
            dict(partitions=[]),
            dict(partitions=[dict(node="/dev/sda3", start=2048, size=1)]),
        ]:
            with self.assertRaises(ValueError):
                e.free_tail(t | bad)

    @unittest.skipUnless(e.shutil.which("sfdisk"), "sfdisk missing")
    def test_image_partitions(self):
        # Sparse regular files only. No loop devices or physical disks.
        for mode in ("bios", "uefi", "encrypted", "home", "alongside"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                name = str(pathlib.Path(tmp) / "test.img")
                with open(name, "wb") as f:
                    capacity = 80 if mode in ("home", "alongside") else 10
                    f.truncate(capacity * 1024**3)
                args = [
                    "sfdisk",
                    "--lock=yes",
                    "--wipe",
                    "never",
                    "--wipe-partitions",
                    "never",
                ]
                extra = dict(label=e.DEMO.replace("64", str(capacity)))

                def write(cmd, script):
                    subprocess.run(
                        cmd + [name],
                        input=script,
                        text=True,
                        capture_output=True,
                        check=True,
                    )

                if mode == "alongside":
                    write(args, "label: gpt\nsize=8GiB,type=L\n")
                    with open(name, "r+b") as f:
                        f.seek(2 * 1024**2)
                        f.write(b"keep-me")
                    old = e.table(name)
                    cap, tag = e.free_tail(old)
                    extra = dict(alongside=True, label=f"{name} {cap} GiB {tag} TEST")
                    args += ["--append"]
                if mode == "bios":
                    extra.update(bios=True)
                if mode == "encrypted":
                    extra.update(crypto=True, unlock="sample-unlock")
                if mode in ("home", "alongside"):
                    extra.update(
                        split=True, home_fs="btrfs", root_size="32", swap="4 GiB"
                    )
                _, dev, script, _ = e.layout(config(**extra))
                write(args + ["--no-act"], script)
                write(args, script)
                parts = e.table(name)["partitions"]
                if mode == "alongside":
                    self.assertEqual(parts[:1], old["partitions"])
                    with open(name, "rb") as f:
                        f.seek(2 * 1024**2)
                        self.assertEqual(f.read(7), b"keep-me")
                    self.assertEqual([x["node"] for x in parts[1:]], list(dev.values()))
                self.assertEqual(len(parts), len(dev) + int(mode == "alongside"))
                for a, b in zip(parts, parts[1:]):
                    self.assertLessEqual(a["start"] + a["size"], b["start"])


if __name__ == "__main__":
    unittest.main()
