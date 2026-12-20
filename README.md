# Arch Setup

[راهنمای فارسی](README.fa.md)

Arch Setup is an independent graphical installer for the official Arch Linux live ISO. We built it to make Arch easier to install while keeping the choices that matter to you. Pick your kernel, filesystem, desktop, browser and extra packages in one place, then review the plan before anything is written to disk.

## Install with one command

**Real installation is the default.** The installer lists actual disks. Partitioning starts only after you confirm the disk path and press the install button. Test in a disposable VM.

1. Boot the [official Arch Linux ISO](https://archlinux.org/download/) in a test VM.
2. Connect to the internet. Ethernet or VMware NAT with DHCP usually works automatically.
3. At the live console, run the following command.

```bash
curl -fL https://raw.githubusercontent.com/Mohammadwh/archinstallerGUI/main/setup.run -o /run/a && bash /run/a
```

For a simulation only, append `--preview` to the launch command. If you already downloaded the file, run `bash /run/a --preview`.

![Arch Setup showing KDE Plasma, GNOME, Hyprland, LUMA and the console-only option](desktop-preview-luma-eclipse.png)

## Verify the download and confirm the disk

> [!WARNING]
> This experimental build has not been tested end to end on Arch Live. Use a disposable x86_64 VM with UEFI or BIOS, Secure Boot off, 4 GiB RAM and an empty virtual disk (10 GiB minimum, 64 GiB recommended for testing). **Blank disk mode replaces the selected disk layout.** Keep physical disks and valuable data disconnected.

To verify before launching, run only the download part of the command above (up to `&&`), then run the following line. The explicit `--install` flag remains optional.

```bash
echo '03f79e603009e2f408c9fcc2166d3118516164057a3ea17da081c3628b712599  /run/a' | sha256sum -c - && bash /run/a --install
```

## Retry package downloads

Setup times a short list of HTTPS mirrors using the core database, prefers faster responses and sets five parallel downloads in a temporary pacman configuration. Mirror speed can change. Package signature checks stay enabled.

For download failures during package checks or pacstrap, Setup rotates mirrors and retries twice. If those attempts fail, reconnect and choose **Retry download**. Keep Setup open. This repeats only the current package step, preserving the partition layout and reusing valid packages in the target cache. Missing, invalid or updated files may still download. **Stop** ends this session. Restarting Setup does not resume a previously closed installation.

## Follow installation progress

The bar tracks installation stages. **Live activity** shows recent output, newest first, with elapsed timestamps. During package downloads, growing partial files may also show the number of MiB received for one package. After 30 seconds without output the time turns amber. A quiet compiler can still be working.

To follow the full log on another live console, run `tail -f /run/arch-setup-install.log`. Save it before rebooting if you need to troubleshoot.

## Testing the 10 GiB minimum

The installer accepts exactly **10 GiB (10,737,418,240 bytes)**. A disk advertised as 10 GB in decimal units is smaller. There is no installer-defined maximum disk size.

1. For a boundary test, attach an empty 10 GiB virtual disk. Choose **Blank disk → Automatic** and set **Swap** to **None** or **ZRAM**.
2. Select **Console** and skip optional apps for the smallest test. Larger package sets, a separate home partition or disk swap may need more space.
3. Review the target and layout before confirming. A disk below 10 GiB should be absent from the list.

In **Free space** mode, only contiguous unallocated space at the end of the disk counts after alignment. Free space inside a filesystem does not count.

In **Blank disk**, confirm the full path and select **Erase & install**. In **Free space**, type `ADD` followed by a space and the disk path, then select **Add & install**. Both modes write to the partition table. There is no rollback.

![Disk layout with separate home and swap](storage.png)

## What you can install

- **Desktop** — KDE Plasma, GNOME, Hyprland or a console-only system. LUMA prefers the latest stable binary release.
- **Storage** — Use ext4, Btrfs or XFS. Set a root size and allocate the rest to /home, or encrypt root with LUKS2 and a separate passphrase. Boot stays unencrypted. Use ZRAM or no swap with encryption.
- **Boot** — Auto picks GRUB on BIOS and systemd-boot on UEFI. GRUB is also available on UEFI.
- **Free space** — Experimental. On UEFI, append to at least 10 GiB of trailing unallocated space on an idle, sequential GPT disk. Adds a separate ESP and firmware entry. No resizing, arbitrary partition editing or automatic Windows menu integration. Use only a disposable VM.
- **Input** — The launcher checks the XKB keymap before the UI opens. Look for `Keyboard map ready (evdev / us)`.
- **Options** — Choose a shell, graphics packages, software profile, Bluetooth, SSH, firewall and VMware tools. NVIDIA open requires compatible hardware.
- **Browsers** — Firefox, Chromium, Vivaldi, Falkon, Zen and Helium. Zen and Helium use the upstream x86_64 AppImage. Installation checks the size and SHA256 against GitHub release metadata before partitioning. They appear in the application menu and are not updated by pacman. Preview skips browser downloads.
- **Software** — Choose a browser, select apps or enter package names from the official Arch repositories.

## Install LUMA from GitHub

Choose **LUMA** to install the [latest stable GitHub release](https://github.com/Mohammadwh/luma-engine/releases/latest). Before partitioning, Setup queries GitHub's `releases/latest` endpoint, downloads the uploaded `luma-<version>-arch-x86_64.tar.zst` asset and verifies its size and SHA256 against GitHub metadata. The binary path uses the bundled runtime list and skips Qt and Rust builds. Preview is offline for LUMA.

If the release API, compatible asset or download is unavailable, Setup automatically fetches [main](https://github.com/Mohammadwh/luma-engine/tree/main) and builds it as the new user. An integrity error stops installation before disk changes. Keep the VM online. After reboot select **Luma (Eclipse)** or **Luma (Software)** in SDDM. This selection occurs at installation time and does not update an existing desktop.

The 10 GiB minimum applies to disk selection. Use a larger test disk (64 GiB recommended) for LUMA dependencies and temporary build files. A build failure can occur after partitioning. Check `/run/arch-setup-install.log` on the live ISO before rebooting.

<details>
<summary>Build and test from source</summary>

On Arch, use Rust stable, Cargo, GCC, pkgconf, libinput, systemd-libs, libxkbcommon, fontconfig and Python 3. Packaging also requires tar and zstd.

```bash
./build.sh
python3 -m unittest -v
./arch-setup --render 1280 800 luma
./package.sh
```

The renderer writes eight PPM images including a sample activity screen. Packaging generates `setup.run` and `SHA256SUMS`. Update the verification commands in both guides when the digest changes.

</details>
