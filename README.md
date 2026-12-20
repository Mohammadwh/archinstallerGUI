# archinstallerGUI

Independent graphical installer for Arch Linux x86_64. Boot the official Arch ISO and connect to the network. You only need the downloaded setup.run on the live system. No second CD, custom ISO or compiler is required.

**Experimental build. Test on a disposable UEFI VM with an empty 64 GiB virtual disk, Secure Boot off, NAT and at least 4 GiB RAM. Never attach physical disks or valuable storage.**

## اجرا از گیت‌هاب

مخزن باید عمومی باشد. فایل setup.run را مستقیماً در ریشهٔ شاخهٔ main قرار دهید. فایل را از حالت فشرده خارج نکنید و در ویرایشگر متن ذخیره نکنید. برای انتشار کل پروژه محتوای پوشه را آپلود کنید تا setup.run در زیرپوشه قرار نگیرد.

بعد از بوت آرچ رسمی و اتصال به اینترنت، برای پیش‌نمایش این دستور را اجرا کنید. از رمز آزمایشی استفاده کنید.

```bash
curl -fL https://raw.githubusercontent.com/Mohammadwh/archinstallerGUI/main/setup.run -o /run/a && bash /run/a
```

اجرای نصب واقعی روی ماشین مجازی آزمایشی با دانلود و بررسی اثر انگشت همین نسخه در یک خط انجام می‌شود. با زدن دکمه نهایی و تأیید مسیر، همه داده‌های دیسک انتخابی از بین می‌روند.

```bash
curl -fL https://raw.githubusercontent.com/Mohammadwh/archinstallerGUI/main/setup.run -o /run/a && echo '18f313945a112254cf3aab003200f9ca3830c521d741339276e83b0f64e5733d  /run/a' | sha256sum -c - && bash /run/a --install
```

## GitHub deployment

Publish setup.run as an ordinary binary Git file in the public main branch. No Git LFS, Pages, Releases or build pipeline needed. Use the raw URL above. Download to a file because the self-extractor reads its own payload. Do not pipe it to bash. When updating the build, replace the expected digest in the command with the value from your trusted local SHA256SUMS before publication.

The short command trusts the current branch. For a verified preview remove --install from the pinned command. The package is staged in /run. The launcher downloads missing input/font dependencies via pacman into tmpfs. The live log /run/arch-setup-install.log disappears on reboot. Actual transfer size depends on the ISO. No graphical installer dependencies are copied into the target. Network profiles are not transferred.

## Installation scope

Automatic whole-disk GPT, 1 GiB FAT32 ESP, remaining space as ext4, Btrfs or XFS. systemd-boot uses the UEFI fallback path. Current UEFI x86_64 ISO only. Disk selection rejects detected signatures, partitions, mounted devices, USB, removable and read-only devices. These checks cannot guarantee a disk has no data. No rollback after partitioning. On failure recreate the disposable virtual disk. No dual boot, manual partitioning, encryption, AUR, automatic NVIDIA setup or migration of Wi-Fi credentials. NetworkManager is enabled. Use nmtui after login if necessary. Passwords pass through stdin. Root is locked and the created user has sudo. Progress is by stage, not byte count.

KDE, GNOME, Hyprland and CLI install directly from official packages. For Hyprland use Super+Q to open kitty with upstream default bindings. LUMA requires your separate trusted luma-engine source tree, including scripts/install-arch.sh, available on the live system. It is not bundled. Run the launcher with the source location, for example:

    LUMA_SOURCE=/run/luma-engine bash /run/a --install

The source is staged in the selected user's home. After the first console login, connect to the network and run `bash ~/luma-engine/scripts/install-arch.sh` as that user. This separate desktop build requires sudo, network access and a working booted system. The preview allows exploring LUMA without source. A click on Refresh in Storage rescans disks and clears the selection.

## Build and validate

Use Rust stable with cargo, gcc, pkgconf, libinput, systemd-libs, libxkbcommon, fontconfig and Python 3. No Rust toolchain required in the live session. Build with ./build.sh, test with python3 -m unittest -v and render the seven pages with ./arch-setup --render 1280 800 from a writable temporary folder with engine.py beside the binary. This creates page0.ppm through page6.ppm. Run ./package.sh with zstd and tar to regenerate setup.run and SHA256SUMS. Slint is used under its available license terms. Review upstream and branding licenses before redistribution.

Tested here with the Slint software renderer offscreen, simulated execution and mocked disk commands. Direct DRM/input, the Arch package transaction and booting the result still require a VMware test.
