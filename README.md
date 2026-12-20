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
> This experimental build has not been tested end to end on Arch Live. Use a disposable x86_64 VM with UEFI, Secure Boot off, 4 GiB RAM and an empty 64 GiB virtual disk. **Installation erases the entire selected disk.** Keep physical disks and valuable data disconnected.

Exit Preview. In the same live session, verify the downloaded file and open installation mode.

```bash
echo '23a0416533bd7d71f9ca86c4066c8d8414038e65b889b080576aad9b700d817b  /run/a' | sha256sum -c - && bash /run/a --install
```

Review the disk path carefully. Installation starts only after you type the path and select **Erase & install**.

## What you can install

- **Desktop** — KDE Plasma, GNOME, Hyprland or a console-only system. LUMA requires a separate source tree and a build after first login.
- **Storage** — Automatic GPT partitioning, systemd-boot and an ext4, Btrfs or XFS root filesystem. Dual boot, manual partitioning and encryption are unsupported.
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
