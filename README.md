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
echo '122caf991c13ae54fdf22f284745b239822d9b85302bb5fc207bd92544ea150b  /run/a' | sha256sum -c - && bash /run/a --install
```

## Testing the 10 GiB minimum

The installer accepts exactly **10 GiB (10,737,418,240 bytes)**. A disk advertised as 10 GB in decimal units is smaller. There is no installer-defined maximum disk size.

1. For a boundary test, attach an empty 10 GiB virtual disk. Choose **Blank disk → Automatic** and set **Swap** to **None** or **ZRAM**.
2. Select **Console** and skip optional apps for the smallest test. Larger package sets, a separate home partition or disk swap may need more space.
3. Review the target and layout before confirming. A disk below 10 GiB should be absent from the list.

In **Free space** mode, only contiguous unallocated space at the end of the disk counts after alignment. Free space inside a filesystem does not count.

In **Blank disk**, confirm the full path and select **Erase & install**. In **Free space**, type `ADD` followed by a space and the disk path, then select **Add & install**. Both modes write to the partition table. There is no rollback.

![Disk layout with separate home and swap](storage.png)

## What you can install

- **Desktop** — KDE Plasma, GNOME, Hyprland or a console-only system. LUMA requires a separate source tree and a build after first login.
- **Storage** — Use ext4, Btrfs or XFS. Set a root size and allocate the rest to /home, or encrypt root with LUKS2 and a separate passphrase. Boot stays unencrypted. Use ZRAM or no swap with encryption.
- **Boot** — Auto picks GRUB on BIOS and systemd-boot on UEFI. GRUB is also available on UEFI.
- **Free space** — Experimental. On UEFI, append to at least 10 GiB of trailing unallocated space on an idle, sequential GPT disk. Adds a separate ESP and firmware entry. No resizing, arbitrary partition editing or automatic Windows menu integration. Use only a disposable VM.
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
