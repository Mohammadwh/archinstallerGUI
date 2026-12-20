import unittest, tempfile, pathlib, subprocess, sys, json
from unittest.mock import patch
import engine as e
def config(**kw):
    p=dict(user="alex",password="dummy-pass123",host="arch",zone="UTC",keyboard="us",locale="en_US",label=e.DEMO,confirm="/dev/vda",desktop=0,browser="Firefox",kernel="linux",fs="ext4",apps=[False]*12,extra="btop")
    p.update(kw)
    return p
class Tests(unittest.TestCase):
    def test_all(self):
        for desktop in range(5):
            for kernel in ['linux','linux-lts','linux-zen','linux-hardened']:
                for fs in ['ext4','btrfs','xfs']:
                    summary,pkgs,dm=e.plan(config(desktop=desktop,kernel=kernel,fs=fs))
                    self.assertTrue({'btop','firefox',kernel}<=set(pkgs))
                    self.assertNotIn('dummy-pass',summary)
                    self.assertEqual(dm,['sddm','gdm','sddm','',''][desktop])
    def test_minimal(self):
        _,pkgs,_=e.plan(config(desktop=4,browser='None',extra=''))
        self.assertFalse({'slint','mesa','firefox','plasma-meta','sddm','gdm'}&set(pkgs))
    def test_invalid(self):
        for arg in [dict(user='root'),dict(zone='../etc'),dict(host='x\n'),dict(extra='-S'),dict(extra='vim;id'),dict(password='a'),dict(fs='tmp'),dict(desktop=-1)]:
            with self.assertRaises(ValueError): e.plan(config(**arg))
    def test_disks(self):
        d=dict(path='/dev/nvme0n1',size=64*1024**3,type='disk',mountpoints=[None])
        self.assertTrue(e.eligible(d))
        for kw in [dict(children=[1]),dict(ro=True),dict(rm=True),dict(fstype='ext4'),dict(tran='usb'),dict(mountpoints=['/']),dict(pttype='gpt'),dict(size=1)]:
            self.assertFalse(e.eligible(d|kw))
    def test_guard(self):
        with patch.object(e.os,'geteuid',return_value=1000),patch.object(e.sp,'run') as run:
            with self.assertRaises(ValueError): e.install(config())
            run.assert_not_called()
    def test_simulation(self):
        output=subprocess.check_output([sys.executable,'-I','engine.py','simulate'],input=json.dumps(config()),text=True)
        self.assertIn('100|',output)
        self.assertNotIn('dummy-pass',output)
    def test_mock_install(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(e,'guard') as guard, patch.object(e,'online',return_value=True), patch.object(e.shutil,'which',return_value=True), patch.object(e,'report'), patch.object(e,'out',side_effect=['vda','vda','fstab','UUID']), patch.object(e,'TARGET',pathlib.Path(tmp)),patch.object(e,'LOG',tmp+'/log'),patch.object(e.sp,'run') as run:
            def fake(argv,**kwargs):
                if 'bootctl' in argv:
                    for f in ['boot/EFI/BOOT/BOOTX64.EFI','boot/vmlinuz-linux','boot/initramfs-linux.img']:
                        path=e.TARGET/f
                        path.parent.mkdir(parents=True,exist_ok=True)
                        path.touch()
                return subprocess.CompletedProcess(argv,0)
            run.side_effect=fake
            e.install(config())
            self.assertEqual(guard.call_count,2)
            self.assertTrue((e.TARGET/'boot/loader/entries/arch.conf').exists())
            self.assertNotIn('dummy-pass',(e.TARGET/'log').read_text())
            self.assertEqual(run.call_args.args[0],('umount','-R','/mnt'))
if __name__=='__main__':unittest.main()
