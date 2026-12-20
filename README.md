# Arch Setup

[راهنمای فارسی](README.fa.md)

Arch Setup is an independent graphical installer for the official Arch Linux live ISO. We built it to make Arch easier to install while keeping the choices that matter to you. Pick your kernel, filesystem, desktop, browser and extra packages in one place, then review the plan before anything is written to disk.

## Try it with one command

1. Boot the [official Arch Linux ISO](https://archlinux.org/download/) in a test VM.
2. Connect to the internet. Ethernet or VMware NAT with DHCP usually works automatically.
3. At the live console, run the following command.

```bash
curl -fL https://raw.githubusercontent.com/Mohammadwh/archinstallerGUI/main/setup.run -o /run/a && bash /run/a
```

**Preview opens by default.** Choose the demo disk, use a sample password and select **Simulate** on the review screen. Your disks stay untouched. The launcher fetches any missing graphics dependencies into temporary memory. You only need the official ISO.

![Arch Setup showing KDE Plasma, GNOME, Hyprland, LUMA and the console-only option](desktop-preview-luma-eclipse.png)

## Test an installation

> [!WARNING]
> This experimental build has not been tested end to end on Arch Live. Use a disposable x86_64 VM with UEFI or BIOS, Secure Boot off, 4 GiB RAM and an empty 64 GiB virtual disk. **Blank disk mode replaces the selected disk layout.** Keep physical disks and valuable data disconnected.

Exit Preview. In the same live session, verify the downloaded file and open installation mode.

```bash
echo 'c9b7a6df0b2ffd3e48b05a4feb5481b229cfb786ba515714efd344876ec4c0cf  /run/a' | sha256sum -c - && bash /run/a --install
```

In **Blank disk**, confirm the full path and select **Erase & install**. In **Free space**, type `ADD` followed by a space and the disk path, then select **Add & install**. Both modes write to the partition table. There is no rollback.

![Disk layout with separate home and swap](storage.png)

## What you can install

- **Desktop** — KDE Plasma, GNOME, Hyprland or a console-only system. LUMA requires a separate source tree and a build after first login.
- **Storage** — Use ext4, Btrfs or XFS. Set a root size and allocate the rest to /home, or encrypt root with LUKS2 and a separate passphrase. Boot stays unencrypted. Use ZRAM or no swap with encryption.
- **Boot** — Auto picks GRUB on BIOS and systemd-boot on UEFI. GRUB is also available on UEFI.
- **Free space** — Experimental. On UEFI, append to at least 32 GiB of trailing unallocated space on an idle, sequential GPT disk. Adds a separate ESP and firmware entry. No resizing, arbitrary partition editing or automatic Windows menu integration. Use only a disposable VM.
- **Input** — The launcher checks the XKB keymap before the UI opens. Look for `Keyboard map ready (evdev / us)`.
- **Options** — Choose a shell, graphics packages, software profile, Bluetooth, SSH, firewall and VMware tools. NVIDIA open requires compatible hardware.
- **Browsers** — Firefox, Chromium, Vivaldi, Falkon, Zen and Helium. Zen and Helium use the upstream x86_64 AppImage. Installation checks the size and SHA256 against GitHub release metadata before partitioning. They appear in the application menu and are not updated by pacman. Preview skips browser downloads.
- **Software** — Choose a browser, select apps or enter package names from the official Arch repositories.

<details>
<summary>Build and test from source</summary>

On Arch, use Rust stable, Cargo, GCC, pkgconf, libinput, systemd-libs, libxkbcommon, fontconfig and Python 3. Packaging also requires tar and zstd.

```bash
./build.sh
python3 -m unittest -v
./arch-setup --render 1280 800
./package.sh
```

The renderer writes seven PPM images. Packaging generates `setup.run` and `SHA256SUMS`. Update the verification commands in both guides when the digest changes.

</details>
