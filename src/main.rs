use serde_json::{json, Value};
use slint::{ComponentHandle, Model, ModelRc, SharedString};
use std::{
    io::{BufRead, BufReader, Write},
    process::{Command, Stdio},
    rc::Rc,
    time::Duration,
};
slint::slint! { export { Setup } from "../ui.slint"; }
fn backend() -> Command {
    let mut c = Command::new("python3");
    c.env_remove("LD_LIBRARY_PATH")
        .env_remove("FONTCONFIG_FILE")
        .arg("-I")
        .arg(std::env::current_exe().unwrap().with_file_name("engine.py"));
    c
}
fn strings(items: Vec<String>) -> ModelRc<SharedString> {
    ModelRc::new(slint::VecModel::from(
        items
            .into_iter()
            .map(SharedString::from)
            .collect::<Vec<_>>(),
    ))
}
fn scan(u: &Setup) {
    u.set_disk(-1);
    u.set_note("".into());
    let o = backend()
        .arg(if u.get_live() { "scan" } else { "demo" })
        .output()
        .unwrap();
    let v: Value = serde_json::from_slice(&o.stdout).unwrap_or(Value::Null);
    u.set_disks(strings(
        serde_json::from_value(v["labels"].clone()).unwrap_or_default(),
    ));
    u.set_online(v["online"] == true);
    u.set_status(
        if !u.get_live() {
            "Preview"
        } else if u.get_online() {
            "Connected"
        } else {
            "Check network"
        }
        .into(),
    );
    u.set_luma(v["luma"] == true);
    if let Some(s) = v["error"].as_str() {
        u.set_note(s.into());
    }
}
fn plan(u: &Setup) -> Value {
    let label = u
        .get_disks()
        .row_data(u.get_disk() as usize)
        .unwrap_or_default();
    json!({"label":label.as_str(),"desktop":u.get_desktop(),"kernel":u.get_kernel().as_str(),"fs":u.get_fs().as_str(),"browser":u.get_browser().as_str(),"zone":u.get_zone().as_str(),"locale":u.get_locale().as_str(),"keyboard":u.get_keyboard().as_str(),"apps":u.get_picks().iter().collect::<Vec<_>>(),"extra":u.get_extra().as_str(),"user":u.get_login().as_str(),"host":u.get_host().as_str(),"password":u.get_pass().as_str(),"confirm":u.get_confirm().as_str()})
}
fn start(u: &Setup, p: Value) {
    let weak = u.as_weak();
    let live = u.get_live();
    u.set_page(7);
    u.set_progress("Checking the installation plan…".into());
    u.set_pass("".into());
    u.set_repeat_pass("".into());
    std::thread::spawn(move || {
        let result = (|| -> Result<(), String> {
            let mut child = backend()
                .arg(if live { "install" } else { "simulate" })
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .spawn()
                .map_err(|e| e.to_string())?;
            child
                .stdin
                .take()
                .unwrap()
                .write_all(p.to_string().as_bytes())
                .map_err(|e| e.to_string())?;
            let mut message = String::new();
            for line in BufReader::new(child.stdout.take().unwrap())
                .lines()
                .map_while(Result::ok)
            {
                if let Some((num, msg)) = line.split_once('|') {
                    let n = num.parse::<i32>().unwrap_or(-1);
                    if n < 0 {
                        message = msg.into();
                        continue;
                    }
                    let txt = msg.to_string();
                    let _ = weak.upgrade_in_event_loop(move |u| {
                        u.set_percent(n);
                        u.set_progress(txt.into());
                    });
                }
            }
            if child.wait().map_err(|e| e.to_string())?.success() {
                Ok(())
            } else {
                Err(if message.is_empty() {
                    "Backend stopped. Check the live console.".into()
                } else {
                    message
                })
            }
        })();
        let _ = weak.upgrade_in_event_loop(move |u| match result {
            Ok(()) => u.set_page(8),
            Err(e) => {
                u.set_page(9);
                u.set_progress(e.into());
            }
        });
    });
}
fn advance(u: &Setup) -> Result<(), String> {
    let n = u.get_page();
    if n >= 8 {
        slint::quit_event_loop().ok();
        return Ok(());
    }
    if n == 2 && u.get_disk() < 0 {
        return Err("Select a blank disk first.".into());
    }
    if n == 3 && u.get_desktop() == 3 && !u.get_luma() {
        return Err("LUMA needs a local source tree. See README for LUMA_SOURCE.".into());
    }
    if n == 5 {
        if u.get_pass() != u.get_repeat_pass() {
            return Err("Passwords do not match.".into());
        }
        let mut c = backend()
            .arg("review")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .map_err(|e| e.to_string())?;
        c.stdin
            .take()
            .unwrap()
            .write_all(plan(u).to_string().as_bytes())
            .map_err(|e| e.to_string())?;
        let o = c.wait_with_output().map_err(|e| e.to_string())?;
        let txt = String::from_utf8_lossy(&o.stdout).to_string();
        if !o.status.success() {
            return Err(txt);
        }
        u.set_summary(txt.into());
    }
    if n == 6 {
        let p = plan(u);
        if u.get_live()
            && Some(u.get_confirm().as_str())
                != p["label"].as_str().unwrap_or("").split_whitespace().next()
        {
            return Err("Enter the exact disk path shown above.".into());
        }
        start(u, p);
    } else {
        u.set_page(n + 1);
    }
    Ok(())
}
struct Head(Rc<slint::platform::software_renderer::MinimalSoftwareWindow>);
impl slint::platform::Platform for Head {
    fn create_window_adapter(
        &self,
    ) -> Result<Rc<dyn slint::platform::WindowAdapter>, slint::PlatformError> {
        Ok(self.0.clone())
    }
    fn duration_since_start(&self) -> Duration {
        Duration::from_secs(1)
    }
}
fn main() -> Result<(), slint::PlatformError> {
    let args: Vec<_> = std::env::args().collect();
    let shot = args.get(1).map(String::as_str) == Some("--render");
    let mut win = None;
    if shot {
        use slint::platform::software_renderer::*;
        let w = MinimalSoftwareWindow::new(RepaintBufferType::NewBuffer);
        slint::platform::set_platform(Box::new(Head(w.clone()))).unwrap();
        win = Some(w);
    }
    let u = Setup::new()?;
    u.set_live(!shot && args.get(1).map(String::as_str) == Some("--install"));
    let mut zones = vec!["UTC".to_string(), "Asia/Tehran".to_string()];
    if let Ok(t) = std::fs::read_to_string("/usr/share/zoneinfo/zone.tab") {
        let mut v: Vec<_> = t
            .lines()
            .filter(|l| !l.starts_with('#'))
            .filter_map(|l| l.split('\t').nth(2))
            .filter(|z| *z != "Asia/Tehran")
            .map(String::from)
            .collect();
        v.sort();
        zones.extend(v);
    }
    u.set_zones(strings(zones));
    scan(&u);
    let w = u.as_weak();
    u.on_refresh(move || scan(&w.unwrap()));
    u.on_quit(|| {
        slint::quit_event_loop().ok();
    });
    let w = u.as_weak();
    u.on_toggle(move |i| {
        let u = w.unwrap();
        let mut v: Vec<_> = u.get_picks().iter().collect();
        v[i as usize] = !v[i as usize];
        u.set_picks(ModelRc::new(slint::VecModel::from(v)));
    });
    let w = u.as_weak();
    u.on_next(move || {
        let u = w.unwrap();
        u.set_note("".into());
        if let Err(e) = advance(&u) {
            u.set_note(e.into())
        }
    });
    if let Some(w) = win {
        let width = args.get(2).unwrap().parse::<usize>().unwrap();
        let height = args.get(3).unwrap().parse::<usize>().unwrap();
        u.show()?;
        w.set_size(slint::PhysicalSize::new(width as _, height as _));
        u.set_login("alex".into());
        u.set_pass("sample12345".into());
        u.set_repeat_pass(u.get_pass());
        u.set_disk(0);
        for i in 0..7 {
            assert_eq!(u.get_page(), i);
            let mut b = vec![slint::Rgb8Pixel::default(); width * height];
            w.request_redraw();
            w.draw_if_needed(|r| {
                r.render(&mut b, width);
            });
            let mut f =
                std::io::BufWriter::new(std::fs::File::create(format!("page{i}.ppm")).unwrap());
            writeln!(f, "P6\n{width} {height}\n255").unwrap();
            for p in b {
                f.write_all(&[p.r, p.g, p.b]).unwrap();
            }
            if i < 6 {
                advance(&u).unwrap();
            }
        }
        return Ok(());
    }
    u.run()
}
