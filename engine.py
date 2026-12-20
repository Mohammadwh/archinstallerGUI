"""Arch Setup. No changes without the explicit install verb on an Arch live system."""

import json, os, re, shutil, subprocess as sp, sys, time
from pathlib import Path
from contextlib import contextmanager

MIN_INSTALL_GIB = 10
MIN_ROOT_GIB = MIN_INSTALL_GIB - 2  # Boot and partition alignment allowance.
LOG = "/run/arch-setup-install.log"
TARGET = Path("/mnt")
LUMA_URL = "https://codeload.github.com/Mohammadwh/luma-engine/tar.gz/refs/heads/main"
DEMO = "/dev/vda    64 GiB    Virtual SSD    DEMO"
DESKTOP = [
    ("KDE Plasma", "plasma-meta konsole dolphin sddm", "sddm"),
    (
        "GNOME",
        "gnome-shell gnome-session gnome-control-center gnome-console nautilus gdm",
        "gdm",
    ),
    (
        "Hyprland",
        "hyprland kitty dolphin wofi waybar xdg-desktop-portal-hyprland sddm",
        "sddm",
    ),
    ("LUMA (latest GitHub release or source)", "git sddm", "sddm"),
    ("Console", "", ""),
]
APPS = "git code docker vlc blender gimp krita libreoffice-fresh thunderbird obs-studio telegram-desktop flatpak".split()


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def out(*args):
    return sp.check_output(args, text=True, stderr=sp.PIPE).strip()


def online():
    return (
        sp.run(
            [
                "curl",
                "-fsS",
                "--max-time",
                "6",
                "-o",
                "/dev/null",
                "https://archlinux.org/",
            ],
            stderr=sp.DEVNULL,
        ).returncode
        == 0
    )


def eligible(d):
    return (
        d["type"] == "disk"
        and re.fullmatch(r"/dev/(?:sd[a-z]+|vd[a-z]+|nvme\d+n\d+)", d["path"])
        and not any(d.get(k) for k in ("rm", "ro", "fstype", "pttype", "children"))
        and d.get("tran") != "usb"
        and not any(d["mountpoints"])
        and d["size"] >= MIN_INSTALL_GIB * 1024**3
    )


def table(dev):
    return json.loads(out("sfdisk", "--json", dev))["partitiontable"]


def partprefix(dev):
    return dev + ("p" if dev[-1].isdigit() else "")


def free_tail(t):
    parts = t["partitions"]
    sector = t["sectorsize"]
    check(
        t["label"] == "gpt"
        and t["unit"] == "sectors"
        and sector in (512, 4096)
        and 1 <= len(parts) <= 123,
        "Unsupported partition table",
    )
    prefix = partprefix(t["device"])
    end = t["firstlba"]
    for i, part in enumerate(parts, 1):
        check(
            part["node"] == prefix + str(i)
            and part["start"] >= end
            and part["size"] > 0,
            "Only sequential GPT layouts are supported",
        )
        end = part["start"] + part["size"]
    align = 1048576 // sector
    start = ((end + align - 1) // align) * align
    cap = (t["lastlba"] + 1 - start) * sector // (1024**3)
    check(cap >= MIN_INSTALL_GIB, "Need at least 10 GiB of trailing unallocated space")
    import hashlib

    tag = hashlib.sha256(json.dumps(t, sort_keys=True).encode()).hexdigest()[:16]
    return cap, f"GPT+{len(parts)}@{start}#{tag}"


def idle(d):
    if any(d.get("mountpoints", [])) or d.get("ro") or d.get("rm"):
        return False
    if any((Path("/sys/class/block") / Path(d["path"]).name / "holders").iterdir()):
        return False
    return True


def disks(append=False):
    data = json.loads(
        out(
            "lsblk",
            "-Jb",
            "-o",
            "NAME,PATH,TYPE,MODEL,SERIAL,MAJ:MIN,SIZE,RO,RM,TRAN,FSTYPE,PTTYPE,MOUNTPOINTS",
        )
    )
    for d in data["blockdevices"]:
        dev = d["path"]
        if not eligible(d | dict(children=[], pttype=None) if append else d):
            continue
        if not idle(d):
            continue
        if append:
            if (
                d.get("pttype") != "gpt"
                or not d.get("children")
                or not all(
                    c["type"] == "part" and not c.get("children") and idle(c)
                    for c in d["children"]
                )
            ):
                continue
            try:
                t = table(dev)
                if len(t["partitions"]) != len(d["children"]) or t["device"] != dev:
                    continue
                capacity, tag = free_tail(t)
            except (ValueError, KeyError, OSError, sp.CalledProcessError):
                continue
        else:
            if out("wipefs", "-n", "-O", "TYPE", "-i", dev):
                continue
            capacity = d["size"] // 1024**3
            tag = "blank"
        yield f"{dev}    {capacity} GiB    {tag}    {(d['model'] or 'Disk').strip()}    {d['serial'] or d['maj:min']}"


def layout(p):
    tokens = p["label"].split()
    check(
        len(tokens) >= 3 and tokens[1].isdigit() and tokens[2] == "GiB",
        "Missing disk capacity",
    )
    cap = int(tokens[1])
    check(cap >= MIN_INSTALL_GIB, "Use a disk of at least 10 GiB")
    bios = p.get("bios", False)
    loader = p.get("loader", "Auto")
    if loader == "Auto":
        loader = "GRUB" if bios else "systemd-boot"
    check(
        loader in ("systemd-boot", "GRUB") and (not bios or loader == "GRUB"),
        "Use GRUB on BIOS",
    )
    swap = p.get("swap", "None")
    check(swap in ("None", "ZRAM", "2 GiB", "4 GiB", "8 GiB", "16 GiB"), "Invalid swap")
    sw = int(swap.split()[0]) if swap.endswith(" GiB") else 0
    encrypted = p.get("crypto", False)
    split = p.get("split", False)
    if encrypted:
        check(
            not split and not sw,
            "Encrypted installs require a single root with no disk swap.",
        )
        check(
            re.fullmatch(r"[ -~]{12,256}", p.get("unlock", "")),
            "Use 12–256 printable ASCII characters for the disk passphrase.",
        )
    room = cap - 2 - sw
    check(room >= MIN_ROOT_GIB, "Not enough space for root")
    if split:
        check(
            re.fullmatch(r"[0-9]{1,7}", str(p.get("root_size", ""))),
            "Enter an integer root size",
        )
        size = int(p["root_size"])
        check(
            MIN_ROOT_GIB <= size <= room - 1,
            "Leave at least 8 GiB for root and 1 GiB for home",
        )
        check(p.get("home_fs") in ("ext4", "btrfs", "xfs"), "Invalid home filesystem")
    parts = []
    if bios:
        parts.append(("bios", "2MiB", "21686148-6449-6E6F-744E-656564454649"))
    parts.append(("boot", "1GiB", "L" if bios else "U"))
    if sw:
        parts.append(("swap", f"{sw}GiB", "S"))
    parts.append(
        (
            "root",
            f"{size}GiB" if split else "",
            "CA7D7CCB-63ED-4C53-861C-1742536059CC" if encrypted else "L",
        )
    )
    if split:
        parts.append(("home", "", "L"))
    script = "label: gpt\n" + "".join(
        (f"size={size}," if size else "") + f'type={kind},name="arch-{role}"\n'
        for role, size, kind in parts
    )
    disk = tokens[0]
    prefix = partprefix(disk)
    offset = 0
    if p.get("alongside"):
        tag = re.fullmatch(r"GPT[+](\d+)@(\d+)#[a-f0-9]{16}", tokens[3])
        check(tag and not bios, "Appending requires an eligible UEFI GPT disk")
        offset, start = map(int, tag.groups())
        check(1 <= offset <= 123 and start > 0, "Invalid GPT range")
        script = f"start={start}," + script.split("\n", 1)[1]
    else:
        check(not tokens[3].startswith("GPT+"), "Choose free space mode")
    devices = {
        role: prefix + str(i + offset) for i, (role, _, _) in enumerate(parts, 1)
    }
    fmt = {
        "root": ("LUKS2 → " if encrypted else "") + p["fs"],
        "boot": "ext4" if bios else "FAT32",
        "home": p.get("home_fs"),
        "swap": "swap",
        "bios": "GRUB",
    }
    lines = ["GPT   /   " + ("BIOS" if bios else "UEFI") + "   /   " + loader]
    if offset:
        lines.append(
            f"Append after partition {offset}. No resizing. New EFI boot entry."
        )
    for role, amount, _ in parts:
        lines.append(
            f"{devices[role]}   {role}   {amount or 'remainder'}   {fmt[role]}"
        )
    if swap == "ZRAM":
        lines.append("ZRAM   /   up to 4 GiB compressed swap")
    return loader, devices, script, "\n".join(lines)


PROFILES = {
    "Custom": "",
    "Developer": "git code base-devel docker python",
    "Office": "libreoffice-fresh thunderbird hunspell",
    "Creator": "gimp krita blender obs-studio",
    "Gaming": "lutris gamemode mangohud gamescope",
}
DRIVERS = {
    "Auto": "",
    "Intel": "vulkan-intel intel-media-driver",
    "AMD": "vulkan-radeon",
    "NVIDIA open": "nvidia-open-dkms nvidia-utils",
    "Mesa": "mesa",
}
SERVICES = {
    "bluetooth": ("bluez bluez-utils", "bluetooth"),
    "firewall": ("ufw", "ufw"),
    "ssh": ("openssh", "sshd"),
    "tools": ("open-vm-tools", "vmtoolsd"),
}


def options(p):
    shell = p.get("shell", "bash")
    gfx = p.get("graphics", "Auto")
    if gfx == "Auto" and p["desktop"] != 4:
        vendors = set()
        for d in Path("/sys/bus/pci/devices").glob("*"):
            try:
                if (d / "class").read_text().startswith("0x03"):
                    vendors.add((d / "vendor").read_text().strip())
            except OSError:
                pass
        gfx = (
            "AMD" if "0x1002" in vendors else "Intel" if "0x8086" in vendors else "Mesa"
        )
    profile = p.get("profile", "Custom")
    check(
        shell in ["bash", "zsh", "fish"] and profile in PROFILES and gfx in DRIVERS,
        "Invalid software options",
    )
    packages = [shell] + PROFILES[profile].split() + DRIVERS[gfx].split()
    if gfx == "NVIDIA open":
        packages.append(p["kernel"] + "-headers")
    if p.get("swap") == "ZRAM":
        packages.append("zram-generator")
    if p.get("crypto"):
        packages.append("cryptsetup")
    if p.get("split"):
        packages.append(
            {"ext4": "e2fsprogs", "btrfs": "btrfs-progs", "xfs": "xfsprogs"}[
                p["home_fs"]
            ]
        )
    for key, (pkgs, _) in SERVICES.items():
        if p.get(key):
            packages += pkgs.split()
    return packages


BROWSERS = {
    "Zen": ("zen-browser/desktop", r"zen-x86_64\.AppImage"),
    "Helium": ("imputnet/helium-linux", r"helium-[0-9.]+-x86_64\.AppImage"),
}


def appimage_asset(name, release):
    repo, pattern = BROWSERS[name]
    matches = [a for a in release["assets"] if re.fullmatch(pattern, a["name"])]
    check(len(matches) == 1, f"No unique x86_64 AppImage for {name}")
    asset = matches[0]
    tag = release["tag_name"]
    check(re.fullmatch(r"[a-zA-Z0-9._-]+", tag), "Unexpected release tag")
    url = f"https://github.com/{repo}/releases/download/{tag}/{asset['name']}"
    check(asset["browser_download_url"] == url, "Unexpected browser URL")
    check(
        re.fullmatch(r"sha256:[a-f0-9]{64}", asset.get("digest") or ""),
        "Missing browser SHA256",
    )
    check(0 < asset["size"] <= 450 * 1024**2, "Invalid AppImage size")
    return url, asset["size"], asset["digest"][7:]


def fetch_browser(name, destination):
    import hashlib

    repo = BROWSERS[name][0]
    curl = [
        "curl",
        "-fsSL",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--retry",
        "2",
        "--connect-timeout",
        "20",
    ]
    try:
        release = json.loads(
            out(
                *curl,
                "--max-time",
                "60",
                f"https://api.github.com/repos/{repo}/releases/latest",
            )
        )
        url, size, digest = appimage_asset(name, release)
        check(
            shutil.disk_usage(destination.parent).free > size + 16 * 1024**2,
            "Insufficient temporary space for " + name,
        )
        sp.run(
            [
                *curl,
                "--max-time",
                "900",
                "--max-filesize",
                str(size),
                "-o",
                str(destination),
                url,
            ],
            check=True,
        )
    except (sp.CalledProcessError, KeyError, json.JSONDecodeError, OSError) as exc:
        raise ValueError(
            f"{name} download failed. Check GitHub access. No partitions changed."
        ) from exc
    check(destination.stat().st_size == size, "Browser file size mismatch")
    with destination.open("rb") as f:
        check(
            hashlib.file_digest(f, "sha256").hexdigest() == digest,
            f"{name} SHA256 mismatch. No partitions changed.",
        )


def add_browser(name, source):
    command = name.lower()
    bindir = TARGET / "usr/local/bin"
    apps = TARGET / "usr/share/applications"
    for d in (bindir, apps):
        d.mkdir(parents=True, exist_ok=True)
        d.chmod(0o755)
    dest = bindir / command
    with source.open("rb") as inp, dest.open("xb") as output:
        shutil.copyfileobj(inp, output)
    dest.chmod(0o755)
    entry = apps / f"archsetup-{command}.desktop"
    entry.write_text(f"""[Desktop Entry]
Type=Application
Name={name} Browser
Exec=/usr/local/bin/{command} %U
Icon=web-browser
Terminal=false
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
""")
    entry.chmod(0o644)


def plan(p):
    check(
        p["kernel"] in ("linux", "linux-lts", "linux-zen", "linux-hardened"),
        "Invalid kernel",
    )
    check(p["fs"] in ("ext4", "xfs", "btrfs"), "Invalid filesystem")
    check(
        p["locale"] in "en_US en_GB fa_IR de_DE fr_FR es_ES it_IT tr_TR ja_JP".split(),
        "Invalid locale",
    )
    check(p["keyboard"] in "us uk de fr es it".split(), "Invalid keyboard")
    z = p["zone"]
    check(
        re.fullmatch(r"[A-Za-z0-9_+/-]+", z)
        and not z.startswith("/")
        and (Path("/usr/share/zoneinfo") / z).is_file(),
        "Unknown time zone",
    )
    check(
        re.fullmatch("[a-z_][a-z0-9_-]{0,30}", p["user"])
        and p["user"]
        not in (
            "root",
            "daemon",
            "bin",
            "nobody",
            "systemd",
            "dbus",
            "ftp",
            "http",
            "mail",
            "polkitd",
            "git",
        ),
        "Choose a non-system username using lowercase letters, digits, _ or -.",
    )
    check(
        re.fullmatch("[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", p["host"]),
        "Enter a valid computer name.",
    )
    check(
        10 <= len(p["password"]) <= 256
        and not re.search(r"[\x00-\x1f:]", p["password"]),
        "Use 10–256 characters without colons or control characters.",
    )
    check(
        p["browser"] in ("None", "Firefox", "Chromium", "Vivaldi", "Falkon", *BROWSERS),
        "Invalid browser",
    )
    check(len(p["label"].split()) >= 4, "Select a valid disk")
    check(p["desktop"] in range(5) and len(p["apps"]) == len(APPS), "Invalid selection")
    title, pkgs, dm = DESKTOP[p["desktop"]]
    extras = p["extra"].split()
    check(
        len(extras) <= 80
        and all(re.fullmatch("[a-z0-9][a-z0-9@+._-]{0,100}", x) for x in extras),
        "Use official package names separated by spaces.",
    )
    apps = [a for a, b in zip(APPS, p["apps"]) if b] + extras
    browser = p["browser"]
    if browser in BROWSERS:
        apps.extend(
            "fuse2 gtk3 nss alsa-lib libxss libxtst libnotify libpulse libxcomposite libxdamage libxrandr libxkbcommon mesa dbus-glib".split()
        )
    elif browser != "None":
        apps.append(p["browser"].lower())
    packages = [
        "base",
        p["kernel"],
        "linux-firmware",
        "sudo",
        "networkmanager",
        "mkinitcpio",
        "dosfstools",
        {"ext4": "e2fsprogs", "btrfs": "btrfs-progs", "xfs": "xfsprogs"}[p["fs"]],
    ]
    if p["desktop"] != 4:
        packages += "mesa pipewire-audio pipewire-pulse wireplumber ttf-dejavu noto-fonts".split()
    cpu = Path("/proc/cpuinfo").read_text()
    if "GenuineIntel" in cpu:
        packages.append("intel-ucode")
    if "AuthenticAMD" in cpu:
        packages.append("amd-ucode")
    loader, _, _, description = layout(p)
    packages += options(p)
    if loader == "GRUB":
        packages += ["grub", "e2fsprogs"]
    services = ", ".join([key for key in SERVICES if p.get(key)]) or "defaults"
    display = re.sub(r"GPT[+]\d+@\d+#[0-9a-f]{16}", "free", p["label"])
    browser_label = browser + (" (AppImage from GitHub)" if browser in BROWSERS else "")
    summary = (
        f"{display}\n{description}\n\n"
        f"{p['user']}@{p['host']}     •     {p['zone']}     •     {p['locale']}     •     {p['keyboard']}\n"
        f"{title}     •     {p['kernel']}    •    {services}\nBrowser   /   {browser_label}\n\nPackages\n"
        + ", ".join(dict.fromkeys(packages + pkgs.split() + apps))
    )
    return summary, list(dict.fromkeys(packages + pkgs.split() + apps)), dm


def report(i, msg):
    print(str(i) + "|" + msg.replace("\n", " "), flush=True)


def clean_activity(line, secrets):
    line = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line).strip()
    if not line or line.startswith(("> ", "https://", "http://")):
        return ""
    for secret in secrets:
        if secret:
            line = line.replace(secret, "[redacted]")
    line = re.sub(r"https?://\S+", "[URL]", line)
    return "".join(c for c in line if c.isprintable())[:240]


def watch_output(stream, stop, secrets):
    # Only the current run. Never block a package manager on the UI.
    pending = b""
    last_sizes = {}
    while True:
        done = stop.wait(0.5)
        try:
            if os.fstat(stream.fileno()).st_size - stream.tell() > 65536:
                stream.seek(-65536, 2)
                stream.readline(65536)
                pending = b""
            data = pending + stream.read(65536)
            lines = data.replace(b"\r", b"\n").split(b"\n")
            pending = b"" if done else lines.pop()
            if len(pending) > 65536:
                pending = b""
            recent = []
            for raw in reversed(lines):
                line = clean_activity(raw.decode(errors="replace"), secrets)
                if line and line not in recent:
                    recent.append(line)
                if len(recent) == 6:
                    break
            for line in reversed(recent):
                report("log", line)
            if not done:
                cache = TARGET / "var/cache/pacman/pkg"
                sizes = {}
                for pattern in ("download-*/*.part", "*.part"):
                    for path in cache.glob(pattern):
                        try:
                            sizes[path] = path.stat().st_size
                        except OSError:
                            continue
                for path, size in sizes.items():
                    if size > last_sizes.get(path, 0):
                        name = path.name.split(".pkg.tar")[0]
                        report(
                            "log",
                            clean_activity(
                                f"Downloading  {size/1048576:.1f} MiB   {name}", secrets
                            ),
                        )
                        break
                last_sizes = sizes
        except OSError:
            pass
        report("tick", "")
        if done:
            return


@contextmanager
def live_output(p):
    import threading

    with open(LOG, "a+b") as stream:
        stream.seek(0, 2)
        stop = threading.Event()
        worker = threading.Thread(
            target=watch_output,
            args=(stream, stop, (p["password"], p.get("unlock"))),
            daemon=True,
        )
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join(timeout=2)


def guard(p):
    check(
        os.geteuid() == 0
        and Path("/run/archiso").is_dir()
        and Path("/etc/arch-release").exists(),
        "Use the official Arch live ISO.",
    )
    check(
        p.get("bios", False) == (not Path("/sys/firmware/efi").is_dir()),
        "Firmware changed. Refresh storage.",
    )
    secure = list(Path("/sys/firmware/efi/efivars").glob("SecureBoot-*"))
    check(not secure or secure[0].read_bytes()[-1] == 0, "Secure Boot is unsupported.")
    append = p.get("alongside", False)
    check(
        p["label"] in list(disks(append))
        and p["confirm"] == ("ADD " if append else "") + p["label"].split()[0],
        "Disk identity changed or confirmation missing.",
    )
    check(
        TARGET.is_dir()
        and not TARGET.is_mount()
        and not TARGET.is_symlink()
        and not any(TARGET.iterdir()),
        "/mnt must be empty and unmounted.",
    )


def unpack_luma(archive, directory):
    import tarfile

    with tarfile.open(archive, "r:gz") as src:
        revision = src.pax_headers.get("comment", "")
        if re.fullmatch("[0-9a-f]{40}", revision):
            report(4, "LUMA main at " + revision)
        members = src.getmembers()
        check(
            members and sum(m.size for m in members) <= 512 * 1024**2,
            "Invalid or oversized LUMA source archive",
        )
        for m in members:
            check(
                (m.isfile() or m.isdir())
                and m.name.split("/")[0] == "luma-engine-main"
                and ".." not in m.name.split("/")
                and "\\" not in m.name,
                "Unexpected LUMA archive entry",
            )
        src.extractall(directory, members=members, filter="data")
    root = directory / "luma-engine-main"
    for path in (
        "scripts/arch-packages.txt",
        "scripts/build-session.sh",
        "scripts/install-session.sh",
        "scripts/test-login-theme.py",
        "scripts/install-file-portal.sh",
        "scripts/install-gtk-layout.sh",
        "desktop/luma.desktop",
        "desktop/CMakeLists.txt",
        "compositor/Cargo.lock",
        "compositor/Cargo.toml",
    ):
        check((root / path).is_file(), "LUMA source missing " + path)
    deps = (root / "scripts/arch-packages.txt").read_text().splitlines()
    deps = [x.strip() for x in deps if x.strip() and not x.startswith("#")]
    check(
        deps and all(re.fullmatch(r"[a-z0-9][a-z0-9@+._-]*", x) for x in deps),
        "Invalid LUMA package list",
    )
    return root, deps


LUMA_REPO = "Mohammadwh/luma-engine"
LUMA_LATEST = f"https://api.github.com/repos/{LUMA_REPO}/releases/latest"


def release_asset(release):
    if release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name", "")
    assets = [
        a
        for a in release.get("assets", [])
        if re.fullmatch(
            r"luma-[0-9]+(?:\.[0-9]+)+-arch-x86_64\.tar\.zst", a.get("name", "")
        )
        and a.get("state") == "uploaded"
    ]
    if not assets:
        return None
    check(
        len(assets) == 1 and re.fullmatch(r"[A-Za-z0-9._-]+", tag),
        "Ambiguous LUMA release",
    )
    a = assets[0]
    url = f"https://github.com/{LUMA_REPO}/releases/download/{tag}/{a['name']}"
    check(a.get("browser_download_url") == url, "Unexpected LUMA release URL")
    check(
        re.fullmatch("sha256:[a-f0-9]{64}", a.get("digest") or ""),
        "Missing LUMA release SHA256",
    )
    check(0 < a["size"] <= 256 * 1024**2, "Invalid LUMA release size")
    return a


def unpack_binary(archive, directory, asset):
    import hashlib, tarfile

    check(archive.stat().st_size == asset["size"], "LUMA release size mismatch")
    with archive.open("rb") as f:
        check(
            "sha256:" + hashlib.file_digest(f, "sha256").hexdigest() == asset["digest"],
            "LUMA SHA256 mismatch. No partitions changed.",
        )
    name = asset["name"].removesuffix(".tar.zst")
    root = directory / name
    total = 0
    with sp.Popen(["zstd", "-dc", str(archive)], stdout=sp.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as src:
            for m in src:
                total += m.size
                check(
                    total <= 512 * 1024**2
                    and (m.isfile() or m.isdir())
                    and m.name.split("/")[0] == name
                    and ".." not in m.name.split("/")
                    and "\\" not in m.name,
                    "Unexpected LUMA binary archive entry",
                )
                src.extract(m, directory, filter="data")
        proc.stdout.read(65536)
        proc.stdout.close()
        check(proc.wait() == 0, "Invalid compressed LUMA release")
    for file in (
        "stage/bin/luma-compositor",
        "stage/bin/luma-desktop",
        "stage/bin/luma-file-chooser",
        "stage/bin/luma-cast.so",
        "scripts/install-session.sh",
        "scripts/install-file-portal.sh",
        "scripts/install-gtk-layout.sh",
        "desktop/luma.desktop",
        "runtime.txt",
    ):
        check((root / file).is_file(), "Incomplete LUMA release: " + file)
    deps = (root / "runtime.txt").read_text().split()
    check(
        deps and all(re.fullmatch(r"[a-z0-9][a-z0-9@+._-]*", d) for d in deps),
        "Invalid LUMA runtime packages",
    )
    return root, deps


def fetch_luma(directory, run):
    curl = [
        "curl",
        "-fsSL",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--retry",
        "2",
        "--connect-timeout",
        "12",
    ]
    try:
        release = json.loads(
            out(*curl, "--max-time", "45", "-H", "Cache-Control: no-cache", LUMA_LATEST)
        )
        asset = release_asset(release)
        if asset:
            report(
                4,
                "Downloading prebuilt LUMA "
                + release["tag_name"]
                + " for Arch x86_64…",
            )
            archive = directory / "luma.tar.zst"
            result = sp.run(
                [
                    *curl,
                    "--max-time",
                    "900",
                    "--max-filesize",
                    str(asset["size"]),
                    "-o",
                    str(archive),
                    asset["browser_download_url"],
                ]
            )
            if result.returncode == 0:
                bundle = unpack_binary(archive, directory, asset)
                archive.unlink()
                report("log", "Verified LUMA " + release["tag_name"] + " SHA256")
                return bundle
            archive.unlink(missing_ok=True)
    except (sp.CalledProcessError, json.JSONDecodeError):
        pass
    report(4, "Stable LUMA binary unavailable. Building from main instead…")
    return fetch_luma_source(directory, run)


def fetch_luma_source(directory, run):
    archive = directory / "luma.tar.gz"
    run(
        "curl",
        "-fsSL",
        "--proto",
        "=https",
        "--retry",
        "3",
        "--connect-timeout",
        "20",
        "--max-time",
        "600",
        "--max-filesize",
        "134217728",
        "-o",
        str(archive),
        LUMA_URL,
    )
    result = unpack_luma(archive, directory)
    archive.unlink()
    return result


def install_luma(source, user, ch):
    import tempfile

    # Keep upstream installation scripts root-owned and build as the new user.
    with tempfile.TemporaryDirectory(dir=TARGET / "var/tmp", prefix="luma-") as tmp:
        folder = Path(tmp)
        folder.chmod(0o755)
        base = "/var/tmp/" + folder.name
        shutil.copytree(source, folder / "src")
        for d in (folder / "src").rglob("*"):
            if d.is_dir():
                d.chmod(0o755)
        (folder / "src").chmod(0o755)
        work = base + "/work"
        if (source / "stage").is_dir() and source.name.endswith("-arch-x86_64"):
            stage = base + "/src/stage"
            report(78, "Checking prebuilt LUMA runtime libraries…")
            ch(
                "runuser",
                "-u",
                user,
                "--",
                "bash",
                "-euc",
                """
for app in luma-desktop luma-compositor luma-file-chooser luma-cast.so; do
    libs=$(ldd "$1/bin/$app")
    if grep -q 'not found' <<< "$libs"; then echo "$libs"; exit 1; fi
done
""",
                "luma-runtime",
                stage,
            )
        else:
            stage = work + "/build/stage"
            ch("install", "-d", "-m", "700", "-o", user, work)
            report(78, "Compiling LUMA Desktop and compositor, running tests…")
            ch(
                "runuser",
                "-u",
                user,
                "--",
                "env",
                "-i",
                "PATH=/usr/bin",
                "HOME=" + work,
                "USER=" + user,
                "LOGNAME=" + user,
                "LANG=C.UTF-8",
                "XDG_RUNTIME_DIR=" + work + "/runtime",
                "LUMA_BUILD_DIR=" + work + "/build",
                "LUMA_JOBS=2",
                "bash",
                "-euc",
                """
    cd "$1/src"
    mkdir -m 700 "$XDG_RUNTIME_DIR"
    python scripts/test-login-theme.py
    bash scripts/build-session.sh
    for app in luma-desktop luma-compositor luma-file-chooser luma-cast.so; do
        libs=$(ldd "$LUMA_BUILD_DIR/stage/bin/$app")
        if grep -q 'not found' <<< "$libs"; then echo "$libs"; exit 1; fi
    done
    """,
                "luma-build",
                base,
            )
        report(86, "Installing LUMA Wayland session and configuring SDDM…")
        ch(
            "env",
            "-i",
            "PATH=/usr/bin",
            "HOME=/root",
            "bash",
            base + "/src/scripts/install-session.sh",
            stage,
        )
        entry = (source / "desktop/luma.desktop").read_bytes()
        check(
            any(
                f.read_bytes() == entry
                for f in (TARGET / "usr/share/wayland-sessions").glob("*.desktop")
            ),
            "LUMA session entry missing",
        )
        exe = re.search(rb"(?m)^TryExec=(/usr/local/lib/[^\r\n]+)", entry)
        check(
            exe and os.access(TARGET / exe[1].decode().lstrip("/"), os.X_OK),
            "LUMA compositor missing",
        )
        ch("systemctl", "set-default", "graphical.target")


class DownloadFailure(ValueError):
    pass


def package_error(output):
    lines = [clean_activity(x, ()) for x in output.splitlines()]
    for line in reversed(lines):
        if re.search(
            r"failed retrieving file|failed to retrieve file |operation too slow|could not resolve host|connection timed out|failed to connect|SSL connection timeout",
            line,
            re.I,
        ):
            return DownloadFailure(line[:185])
    for line in reversed(lines):
        if re.search(
            r"error:|fatal:|No space left|invalid option", line, re.I
        ) and not re.search(
            "Failed to install packages to new root|failed to commit transaction|failed to synchronize all databases",
            line,
            re.I,
        ):
            return ValueError(line[:185])
    return ValueError("Package installation failed. Check /run/arch-setup-install.log")


def probe_mirror(url):
    probe = (
        url.replace("$repo", "core").replace("$arch", "x86_64").rstrip("/") + "/core.db"
    )
    try:
        elapsed = out(
            "curl",
            "-fsSL",
            "--proto",
            "=https",
            "--connect-timeout",
            "3",
            "--max-time",
            "7",
            "-o",
            "/dev/null",
            "-w",
            "%{time_total}",
            probe,
        )
        return float(elapsed)
    except (ValueError, OSError, sp.CalledProcessError):
        return float("inf")


def ranked_mirrors(text):
    from concurrent.futures import ThreadPoolExecutor

    mirrors = list(
        dict.fromkeys(re.findall(r"(?m)^\s*Server\s*=\s*(https://\S+)", text))
    )
    if not mirrors:
        return []
    candidates = mirrors[:6]
    for host in (
        "geo.mirror.pkgbuild.com",
        "mirrors.kernel.org/archlinux",
        "mirror.rackspace.com/archlinux",
    ):
        url = "https://" + host + "/$repo/os/$arch"
        if url not in candidates:
            candidates.append(url)
    with ThreadPoolExecutor(max_workers=9) as pool:
        scores = sorted(zip(pool.map(probe_mirror, candidates), candidates))
    return list(dict.fromkeys([url for t, url in scores if t < float("inf")] + mirrors))


def mirror_config(directory, mirrors):
    config = Path("/etc/pacman.conf")
    if not mirrors:
        return []
    original = config.read_text()
    servers = "\n".join("Server = " + x for x in mirrors)
    custom, n = re.subn(
        r"(?m)^[ \t]*Include[ \t]*=[ \t]*/etc/pacman.d/mirrorlist[ \t]*$",
        lambda _: servers,
        original,
    )
    if not n:
        return []
    custom = re.sub(r"(?m)^[ \t]*ParallelDownloads[ \t]*=.*$", "", custom)
    custom = custom.replace("[options]", "[options]\nParallelDownloads = 5", 1)
    path = Path(directory) / "pacman.conf"
    path.write_text(custom)
    return ["-C", str(path)]


def with_retries(directory, mirrors, operation, stage):
    attempt = 0
    while True:
        try:
            return operation(mirror_config(directory, mirrors))
        except DownloadFailure as exc:
            report("log", str(exc))
            if len(mirrors) > 1:
                mirrors.append(mirrors.pop(0))
            if attempt < 2:
                attempt += 1
                report(
                    stage,
                    f"Download interrupted. Switching mirrors and retrying ({attempt}/2)…",
                )
                time.sleep(2 * attempt)
            else:
                report(
                    "retry",
                    str(exc) + "  Retry keeps the current disk layout and cache.",
                )
                if sys.stdin.readline().strip() != "retry":
                    raise ValueError(
                        "Stopped after download failure. " + str(exc)
                    ) from exc
                attempt = 0
            if mirrors:
                report(
                    "log",
                    "Preferred mirror: "
                    + mirrors[0].removeprefix("https://").split("/")[0],
                )


def install(p):
    _, packages, dm = plan(p)
    guard(p)
    disk = p["label"].split()[0]
    append = p.get("alongside", False)
    loader, devices, script, _ = layout(p)
    bios = p.get("bios", False)
    esp, root = devices["boot"], devices["root"]
    encrypted = p.get("crypto", False)
    mapper = "archsetup_root"
    if encrypted:
        check(not Path("/dev/mapper/" + mapper).exists(), "Mapping already exists")
    needed = ["mkfs.ext4"] if bios else []
    if encrypted:
        needed += ["cryptsetup"]
    if append:
        needed.append("efibootmgr")
        check(
            Path("/sys/firmware/efi/efivars").is_mount()
            and os.access("/sys/firmware/efi/efivars", os.W_OK),
            "EFI variables unavailable",
        )

    if "home" in devices:
        needed += ["mkfs." + p["home_fs"]]
    if "swap" in devices:
        needed += ["mkswap"]
    fs = p["fs"]
    for cmd in needed + [
        "sfdisk",
        "mkfs.fat",
        "mkfs." + fs,
        "mount",
        "umount",
        "pacstrap",
        "arch-chroot",
        "genfstab",
        "udevadm",
        "pacman",
        "blkid",
    ]:
        check(shutil.which(cmd), "Missing live tool " + cmd)
    check(online(), "Cannot reach archlinux.org.")
    import tempfile

    with open(LOG, "a", encoding="utf8") as log, tempfile.TemporaryDirectory(
        prefix="arch-browser-"
    ) as tmp:
        browser = p["browser"]
        image = Path(tmp) / "browser.AppImage"
        if browser in BROWSERS:
            report(2, f"Downloading and verifying {browser} before disk changes…")
            fetch_browser(browser, image)

        def run(*args, data=None):
            log.write("> " + " ".join(args) + "\n")
            log.flush()
            offset = log.tell()
            result = sp.run(
                args,
                input=data,
                stdin=sp.DEVNULL if data is None else None,
                text=True,
                stdout=log,
                stderr=log,
                umask=0o022,
            )
            if result.returncode:
                if args[0] in ("pacman", "pacstrap"):
                    with open(LOG, "rb") as errors:
                        errors.seek(
                            max(offset, os.fstat(errors.fileno()).st_size - 131072)
                        )
                        raise package_error(errors.read().decode(errors="replace"))
                name = "LUMA build" if "luma-build" in args else " ".join(args[:3])
                raise ValueError(name + " failed. See /run/arch-setup-install.log")

        def ch(*args, **kw):
            run("arch-chroot", "/mnt", *args, **kw)

        def write(path, s, mode=0o644):
            f = TARGET / path
            missing = [d for d in f.parents if not d.exists()]
            f.parent.mkdir(parents=True, exist_ok=True)
            for d in missing:
                d.chmod(0o755)
            f.write_text(s + "\n")
            f.chmod(mode)

        if p["desktop"] == 3:
            report(4, "Checking the latest stable LUMA release on GitHub…")
            luma_source, deps = fetch_luma(Path(tmp), run)
            packages = list(dict.fromkeys(packages + deps))
        report(5, "Checking repository packages before writing to disk…")
        mirror_file = Path("/etc/pacman.d/mirrorlist")
        report(5, "Testing HTTPS mirrors…")
        mirrors = (
            ranked_mirrors(mirror_file.read_text()) if mirror_file.exists() else []
        )

        def preflight(cfg):
            cfg = ["--config", cfg[1]] if cfg else []
            report(6, "Checking packages before disk changes…")
            run("pacman", *cfg, "-Sy", "--noconfirm")
            run("pacman", *cfg, "-Sp", "--noconfirm", "--", *packages)

        with_retries(tmp, mirrors, preflight, 6)
        guard(p)
        report(12, "Creating the EFI and root partitions…")
        flags = ["--lock=yes", "--wipe", "never", "--wipe-partitions", "never"]
        if append:
            old = table(disk)
            check(free_tail(old)[1] == p["label"].split()[3], "GPT changed")
            flags.append("--append")
        run("sfdisk", "--no-act", *flags, disk, data=script)
        guard(p)
        run("sfdisk", *flags, disk, data=script)
        run("udevadm", "settle")
        if append:
            new = table(disk)
            count = len(old["partitions"])
            check(
                new["id"] == old["id"]
                and new["partitions"][:count] == old["partitions"],
                "Original GPT changed. Formatting stopped.",
            )
            added = new["partitions"][count:]
            check(
                [x["node"] for x in added] == list(devices.values())
                and added[0]["start"]
                >= int(p["label"].split()[3].split("@")[1].split("#")[0]),
                "Appended range mismatch",
            )
            check(
                all(x["start"] >= added[0]["start"] for x in added),
                "Unexpected partition bounds",
            )
        for part in devices.values():
            check(
                out("lsblk", "-ndo", "PKNAME", part) == Path(disk).name,
                "Partition identity check failed.",
            )
        if bios:
            run("mkfs.ext4", esp)
        else:
            run("mkfs.fat", "-F", "32", esp)
        mounted = opened = False
        try:
            if encrypted:
                report(17, "Creating encrypted root…")
                key = p["unlock"]
                run(
                    "cryptsetup",
                    "luksFormat",
                    "--batch-mode",
                    "--type",
                    "luks2",
                    "--key-file",
                    "-",
                    root,
                    data=key,
                )
                luks = out("cryptsetup", "luksUUID", root)
                check(re.fullmatch(r"[a-fA-F0-9-]{36}", luks), "Invalid LUKS UUID")
                run("cryptsetup", "open", "--key-file", "-", root, mapper, data=key)
                opened = True
                root = "/dev/mapper/" + mapper
            report(20, "Formatting and mounting filesystems…")
            run("mkfs." + fs, root)
            run("mount", root, "/mnt")
            mounted = True
            (TARGET / "boot").mkdir(exist_ok=True)
            (TARGET / "boot").chmod(0o755)
            if bios:
                run("mount", esp, "/mnt/boot")
            else:
                run("mount", "-o", "umask=0077", esp, "/mnt/boot")
            if "home" in devices:
                (TARGET / "home").mkdir(exist_ok=True)
                (TARGET / "home").chmod(0o755)
                run("mkfs." + p["home_fs"], devices["home"])
                run("mount", devices["home"], "/mnt/home")
            if "swap" in devices:
                run("mkswap", devices["swap"])
            report(25, "Downloading and installing the selected packages…")

            def bootstrap(cfg):
                report(25, "Installing packages and reusing the target cache…")
                run("pacstrap", "-K", *cfg, "/mnt", *packages)

            with_retries(tmp, mirrors, bootstrap, 25)
            if browser in BROWSERS:
                report(70, f"Installing {browser}…")
                add_browser(browser, image)
            report(74, "Setting locale, network and administrator account…")
            fstab = out("genfstab", "-U", "/mnt")
            if "swap" in devices:
                swap_id = out("blkid", "-s", "UUID", "-o", "value", devices["swap"])
                check(swap_id, "Missing swap UUID")
                fstab += "\nUUID=" + swap_id + " none swap defaults 0 0"
            if p.get("swap") == "ZRAM":
                write(
                    "etc/systemd/zram-generator.conf",
                    "[zram0]\nzram-size = min(ram / 2, 4096)",
                )
            write("etc/fstab", fstab)
            write("etc/hostname", p["host"])
            locale = p["locale"] + ".UTF-8"
            write("etc/locale.gen", locale + " UTF-8")
            write("etc/locale.conf", "LANG=" + locale)
            write("etc/vconsole.conf", "KEYMAP=" + p["keyboard"])
            ch("locale-gen")
            ch("ln", "-sf", "/usr/share/zoneinfo/" + p["zone"], "/etc/localtime")
            ch(
                "useradd",
                "-m",
                "-G",
                "wheel",
                "-s",
                "/usr/bin/" + p.get("shell", "bash"),
                p["user"],
            )
            ch("chpasswd", data=p["user"] + ":" + p["password"] + "\n")
            ch("passwd", "-l", "root")
            write("etc/sudoers.d/10-wheel", "%wheel ALL=(ALL:ALL) ALL", 0o440)
            ch("visudo", "-c")
            ch("systemctl", "enable", "NetworkManager")
            for name, (_, unit) in SERVICES.items():
                if p.get(name):
                    ch("systemctl", "enable", unit)
            if p.get("firewall"):
                cfg = TARGET / "etc/ufw/ufw.conf"
                if p.get("ssh"):
                    ch("ufw", "allow", "22/tcp")
                write(
                    "etc/ufw/ufw.conf",
                    cfg.read_text().replace("ENABLED=no", "ENABLED=yes"),
                )
            if p["desktop"] == 3:
                install_luma(luma_source, p["user"], ch)
            if dm:
                ch("systemctl", "enable", dm)
            report(90, "Building initramfs and installing " + loader + "…")
            kernel = p["kernel"]
            unlock = ""
            if encrypted:
                write(
                    "etc/mkinitcpio.conf.d/90-arch-setup.conf",
                    "HOOKS=(base systemd autodetect microcode modconf kms keyboard block sd-encrypt filesystems fsck)",
                )
                unlock = f"rd.luks.name={luks}={mapper} "
            ch("mkinitcpio", "-P")
            uuid = out("blkid", "-s", "UUID", "-o", "value", root)
            check(uuid, "Missing root UUID")
            files = ["vmlinuz-" + kernel, "initramfs-" + kernel + ".img"]
            if loader == "systemd-boot":
                ch("bootctl", "--esp-path=/boot", "--no-variables", "install")
                write("boot/loader/loader.conf", "default arch.conf\ntimeout 3")
                write(
                    "boot/loader/entries/arch.conf",
                    f"title Arch Linux\nlinux /vmlinuz-{kernel}\ninitrd /initramfs-{kernel}.img\noptions {unlock}root=UUID={uuid} rw",
                )
                files.append("EFI/BOOT/BOOTX64.EFI")
            else:
                if bios:
                    ch("grub-install", "--target=i386-pc", disk)
                else:
                    ch(
                        "grub-install",
                        "--target=x86_64-efi",
                        "--efi-directory=/boot",
                        "--removable",
                        "--no-nvram",
                    )
                    files.append("EFI/BOOT/BOOTX64.EFI")
                if encrypted:
                    with (TARGET / "etc/default/grub").open("a") as f:
                        f.write('\nGRUB_CMDLINE_LINUX="' + unlock + '"\n')
                ch("grub-mkconfig", "-o", "/boot/grub/grub.cfg")
                files.append("grub/grub.cfg")
            for f in files:
                check((TARGET / "boot" / f).is_file(), "Missing " + f)
            if append:
                run(
                    "efibootmgr",
                    "--create-only",
                    "--disk",
                    disk,
                    "--part",
                    str(count + 1),
                    "--label",
                    "Arch Setup",
                    "--loader",
                    r"\EFI\BOOT\BOOTX64.EFI",
                )
            run("sync")
        finally:
            if mounted:
                run("umount", "-R", "/mnt")
            if opened:
                run("cryptsetup", "close", mapper)
    report(
        100,
        (
            "Installed. Use the firmware boot menu to select Arch Setup."
            if append
            else "Installed. Exit, remove the ISO and reboot."
        )
        + (" Select Luma (Eclipse) at sign-in." if p["desktop"] == 3 else ""),
    )


def main(mode):
    if mode in ("scan", "demo"):
        live = mode == "scan"
        append = sys.argv[2:3] == ["append"]
        labels = (
            list(disks(append))
            if live
            else (
                ["/dev/vda    64 GiB    GPT+2@67108864#0000000000000000    DEMO"]
                if append
                else [DEMO]
            )
        )
        print(
            json.dumps(
                dict(
                    labels=labels,
                    sizes=[int(x.split()[1]) for x in labels],
                    bios=live and not Path("/sys/firmware/efi").is_dir(),
                    online=live and online(),
                )
            )
        )
        return
    p = json.loads(sys.stdin.readline())
    summary = plan(p)[0]
    if mode == "review":
        print(summary)
    elif mode == "simulate":
        for i, s in [
            (10, "Checking choices"),
            (30, "Planning partitions"),
            (55, "Resolving selections"),
            (85, "Reviewing boot settings"),
            (100, "Preview finished. No changes were made."),
        ]:
            report(i, "Simulation   /   " + s)
            time.sleep(0.45)
            report("tick", "")
    elif mode == "install":
        with live_output(p):
            install(p)
    else:
        raise ValueError("Unknown mode")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main(sys.argv[1])
    except Exception as e:
        if sys.argv[1] == "scan":
            print(json.dumps(dict(error=str(e))))
        elif sys.argv[1] == "review":
            print(str(e))
        else:
            report(-1, str(e))
        sys.exit(1)
