"""Arch Setup. No changes without the explicit install verb on an Arch live system."""
import json, os, re, shutil, subprocess as sp, sys, time
from pathlib import Path

LOG = '/run/arch-setup-install.log'
TARGET = Path('/mnt')
SOURCE = Path(os.environ.get('LUMA_SOURCE','/run/luma-engine'))
DEMO = '/dev/vda    64 GiB    Virtual SSD    DEMO'
DESKTOP = [
 ('KDE Plasma','plasma-meta konsole dolphin sddm','sddm'),
 ('GNOME','gnome-shell gnome-session gnome-control-center gnome-console nautilus gdm','gdm'),
 ('Hyprland','hyprland kitty dolphin wofi waybar xdg-desktop-portal-hyprland sddm','sddm'),
 ('LUMA (finish at first login)','git',''),
 ('Console','', '')]
APPS = 'git code docker vlc blender gimp krita libreoffice-fresh thunderbird obs-studio telegram-desktop flatpak'.split()
def check(ok,msg):
    if not ok: raise ValueError(msg)
def out(*args):
    return sp.check_output(args,text=True,stderr=sp.PIPE).strip()
def online():
    return sp.run(['curl','-fsS','--max-time','6','-o','/dev/null','https://archlinux.org/'],stderr=sp.DEVNULL).returncode==0
def eligible(d):
    return (d['type']=='disk' and re.fullmatch(r'/dev/(?:sd[a-z]+|vd[a-z]+|nvme\d+n\d+)',d['path'])
        and not any(d.get(k) for k in ('rm','ro','fstype','pttype','children'))
        and d.get('tran')!='usb' and not any(d['mountpoints']) and d['size']>=32*1024**3)
def disks():
    data=json.loads(out('lsblk','-Jb','-o','PATH,TYPE,MODEL,SERIAL,MAJ:MIN,SIZE,RO,RM,TRAN,FSTYPE,PTTYPE,MOUNTPOINTS'))
    for d in data['blockdevices']:
        if not eligible(d): continue
        dev=d['path']
        if any((Path('/sys/class/block')/Path(dev).name/'holders').iterdir()): continue
        if out('wipefs','-n','-O','TYPE','-i',dev): continue
        yield f"{dev}    {d['size']//1024**3} GiB    {d['model'] or 'Disk'}    {d['serial'] or d['maj:min']}"
def plan(p):
    check(p['kernel'] in ('linux','linux-lts','linux-zen','linux-hardened'),'Invalid kernel')
    check(p['fs'] in ('ext4','xfs','btrfs'),'Invalid filesystem')
    check(p['locale'] in 'en_US en_GB fa_IR de_DE fr_FR es_ES it_IT tr_TR ja_JP'.split(),'Invalid locale')
    check(p['keyboard'] in 'us uk de fr es it'.split(),'Invalid keyboard')
    z=p['zone']
    check(re.fullmatch(r'[A-Za-z0-9_+/-]+',z) and not z.startswith('/') and (Path('/usr/share/zoneinfo')/z).is_file(),'Unknown time zone')
    check(re.fullmatch('[a-z_][a-z0-9_-]{0,30}',p['user']) and p['user'] not in ('root','daemon','bin','nobody','systemd','dbus','ftp','http','mail','polkitd','git'),'Choose a non-system username using lowercase letters, digits, _ or -.')
    check(re.fullmatch('[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?',p['host']),'Enter a valid computer name.')
    check(10<=len(p['password'])<=256 and not re.search(r'[\x00-\x1f:]',p['password']),'Use 10–256 characters without colons or control characters.')
    check(p['browser'] in ('None','Firefox','Chromium','Vivaldi','Falkon'),'Invalid browser')
    check(p['desktop'] in range(5) and len(p['apps'])==len(APPS),'Invalid selection')
    title,pkgs,dm=DESKTOP[p['desktop']]
    extras=p['extra'].split()
    check(len(extras)<=80 and all(re.fullmatch('[a-z0-9][a-z0-9@+._-]{0,100}',x) for x in extras),'Use official package names separated by spaces.')
    apps=[a for a,b in zip(APPS,p['apps']) if b]+extras
    if p['browser']!='None': apps.append(p['browser'].lower())
    packages=['base',p['kernel'],'linux-firmware','sudo','networkmanager','mkinitcpio','dosfstools',{'ext4':'e2fsprogs','btrfs':'btrfs-progs','xfs':'xfsprogs'}[p['fs']]]
    if p['desktop']!=4: packages+='mesa pipewire-audio pipewire-pulse wireplumber ttf-dejavu noto-fonts'.split()
    cpu=Path('/proc/cpuinfo').read_text()
    if 'GenuineIntel' in cpu: packages.append('intel-ucode')
    if 'AuthenticAMD' in cpu: packages.append('amd-ucode')
    summary=(f"{p['label']}\nGPT   /   1 GiB EFI   /   {p['fs']} root   /   systemd-boot\n\n"
        f"{p['user']}@{p['host']}     •     {p['zone']}     •     {p['locale']}     •     {p['keyboard']}\n"
        f"{title}     •     {p['kernel']}\n\nPackages\n"+', '.join(dict.fromkeys(packages+pkgs.split()+apps)))
    return summary,list(dict.fromkeys(packages+pkgs.split()+apps)),dm
def report(i,msg):
    print(str(i)+'|'+msg.replace('\n',' '),flush=True)
def guard(p):
    check(os.geteuid()==0 and Path('/run/archiso').is_dir() and Path('/etc/arch-release').exists(),'Use the official Arch live ISO.')
    check(Path('/sys/firmware/efi/efivars').is_dir(),'Boot the ISO in UEFI mode.')
    secure=list(Path('/sys/firmware/efi/efivars').glob('SecureBoot-*'))
    check(not secure or secure[0].read_bytes()[-1]==0,'Secure Boot is unsupported.')
    check(p['label'] in list(disks()) and p['confirm']==p['label'].split()[0],'Disk identity changed or confirmation missing.')
    check(TARGET.is_dir() and not TARGET.is_mount() and not TARGET.is_symlink() and not any(TARGET.iterdir()),'/mnt must be empty and unmounted.')
    if p['desktop']==3: check((SOURCE/'scripts/install-arch.sh').is_file(),'LUMA source missing.')
def install(p):
    _,packages,dm=plan(p)
    guard(p)
    disk=p['confirm']
    prefix=disk+('p' if disk[-1].isdigit() else '')
    esp,root=prefix+'1',prefix+'2'
    fs=p['fs']
    for cmd in ['sfdisk','mkfs.fat','mkfs.'+fs,'mount','umount','pacstrap','arch-chroot','genfstab','udevadm','pacman','blkid']:
        check(shutil.which(cmd),'Missing live tool '+cmd)
    check(online(),'Cannot reach archlinux.org.')
    with open(LOG,'a',encoding='utf8') as log:
        def run(*args,data=None):
            log.write('> '+' '.join(args)+'\n');log.flush()
            check(sp.run(args,input=data,text=True,stdout=log,stderr=log).returncode==0,'Failed: '+' '.join(args)+' | See /run/arch-setup-install.log')
        def ch(*args,**kw):run('arch-chroot','/mnt',*args,**kw)
        def write(path,s,mode=0o644):
            f=TARGET/path
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_text(s+'\n')
            f.chmod(mode)
        report(5,'Checking repository packages before writing to disk…')
        run('pacman','-Sy','--noconfirm')
        run('pacman','-Sp','--noconfirm','--',*packages)
        guard(p)
        report(12,'Creating the EFI and root partitions…')
        run('sfdisk','--lock=yes',disk,data='label: gpt\nsize=1GiB,type=U\ntype=L\n')
        run('udevadm','settle')
        for part in [esp,root]:
            check(out('lsblk','-ndo','PKNAME',part)==Path(disk).name,'Partition identity check failed.')
        run('mkfs.fat','-F','32',esp)
        run('mkfs.'+fs,root)
        run('mount',root,'/mnt')
        try:
            (TARGET/'boot').mkdir(exist_ok=True)
            run('mount','-o','umask=0077',esp,'/mnt/boot')
            report(25,'Downloading and installing the selected packages…')
            run('pacstrap','-K','/mnt',*packages)
            report(74,'Setting locale, network and administrator account…')
            write('etc/fstab',out('genfstab','-U','/mnt'))
            write('etc/hostname',p['host'])
            locale=p['locale']+'.UTF-8'
            write('etc/locale.gen',locale+' UTF-8')
            write('etc/locale.conf','LANG='+locale)
            write('etc/vconsole.conf','KEYMAP='+p['keyboard'])
            ch('locale-gen')
            ch('ln','-sf','/usr/share/zoneinfo/'+p['zone'],'/etc/localtime')
            ch('useradd','-m','-G','wheel','-s','/bin/bash',p['user'])
            ch('chpasswd',data=p['user']+':'+p['password']+'\n')
            ch('passwd','-l','root')
            write('etc/sudoers.d/10-wheel','%wheel ALL=(ALL:ALL) ALL',0o440)
            ch('visudo','-c')
            ch('systemctl','enable','NetworkManager')
            if dm: ch('systemctl','enable',dm)
            if p['desktop']==3:
                dest=TARGET/'home'/p['user']/'luma-engine'
                shutil.copytree(SOURCE,dest,symlinks=True,ignore=shutil.ignore_patterns('.git','target','build*','*.log'))
                ch('chown','-hR',p['user'],f"/home/{p['user']}/luma-engine")
                write('etc/issue','LUMA: connect with nmtui, then run bash ~/luma-engine/scripts/install-arch.sh after login.')
            report(90,'Building initramfs and installing systemd-boot…')
            kernel=p['kernel']
            ch('mkinitcpio','-P')
            ch('bootctl','--esp-path=/boot','--no-variables','install')
            uuid=out('blkid','-s','UUID','-o','value',root)
            check(uuid,'Missing root UUID')
            write('boot/loader/loader.conf','default arch.conf\ntimeout 3')
            write('boot/loader/entries/arch.conf',f'title Arch Linux\nlinux /vmlinuz-{kernel}\ninitrd /initramfs-{kernel}.img\noptions root=UUID={uuid} rw')
            for f in ['EFI/BOOT/BOOTX64.EFI','vmlinuz-'+kernel,'initramfs-'+kernel+'.img']:
                check((TARGET/'boot'/f).is_file(),'Missing '+f)
            run('sync')
        finally:
            run('umount','-R','/mnt')
    report(100,'Installed. Exit, remove the ISO and reboot.'+(' Finish LUMA after signing in.' if p['desktop']==3 else ''))
def main(mode):
    if mode in ('scan','demo'):
        live=mode=='scan'
        print(json.dumps(dict(labels=list(disks()) if live else [DEMO],online=live and online(),luma=not live or (SOURCE/'scripts/install-arch.sh').is_file())))
        return
    p=json.load(sys.stdin)
    summary=plan(p)[0]
    if mode=='review': print(summary)
    elif mode=='simulate':
        for i,s in [(10,'Checking choices'),(30,'Planning partitions'),(55,'Resolving selections'),(85,'Reviewing boot settings'),(100,'Preview finished. No changes were made.')]:
            report(i,'Simulation   /   '+s);time.sleep(.45)
    elif mode=='install': install(p)
    else: raise ValueError('Unknown mode')
if __name__=='__main__':
    os.umask(0o077)
    try: main(sys.argv[1])
    except Exception as e:
        if sys.argv[1]=='scan': print(json.dumps(dict(error=str(e))))
        elif sys.argv[1]=='review': print(str(e))
        else: report(-1,str(e))
        sys.exit(1)
