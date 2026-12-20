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
        .env_remove("XKB_CONFIG_ROOT")
        .env_remove("LIBINPUT_QUIRKS_DIR")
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
    u.set_confirm("".into());
    u.set_note("".into());
    u.set_disks(strings(Vec::new()));
    let o = backend()
        .arg(if u.get_live() { "scan" } else { "demo" })
        .arg(if u.get_alongside() { "append" } else { "blank" })
        .output();
    let Ok(o) = o else {
        u.set_note("Cannot start the storage scanner.".into());
        return;
    };
    let v: Value = serde_json::from_slice(&o.stdout).unwrap_or(Value::Null);
    u.set_sizes(ModelRc::new(slint::VecModel::from(
        serde_json::from_value::<Vec<i32>>(v["sizes"].clone()).unwrap_or_default(),
    )));
    u.set_bios(v["bios"] == true);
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
    if let Some(s) = v["error"].as_str() {
        u.set_note(s.into());
    }
}
fn plan(u: &Setup) -> Value {
    let label = u
        .get_disks()
        .row_data(u.get_disk() as usize)
        .unwrap_or_default();
    json!({"alongside":u.get_alongside(),
        "bios":u.get_bios(),
        "split":u.get_split_home(),
        "root_size":u.get_root_size().as_str(),
        "home_fs":u.get_home_fs().as_str(),
        "swap":u.get_swap().as_str(),
        "crypto":u.get_crypto(),
        "unlock":if u.get_crypto(){u.get_unlock()}else{SharedString::default()}.as_str(),
        "loader":u.get_loader().as_str(),
        "shell":u.get_shell().as_str(),
        "profile":u.get_profile().as_str(),
        "graphics":u.get_graphics().as_str(),
        "bluetooth":u.get_bluetooth(),
        "ssh":u.get_ssh(),
        "firewall":u.get_firewall(),
        "tools":u.get_tools(),
        "label":label.as_str(),
        "desktop":u.get_desktop(),
        "kernel":u.get_kernel().as_str(),
        "fs":u.get_fs().as_str(),
        "browser":u.get_browser().as_str(),
        "zone":u.get_zone().as_str(),
        "locale":u.get_locale().as_str(),
        "keyboard":u.get_keyboard().as_str(),
        "apps":u.get_picks().iter().collect::<Vec<_>>(),
        "extra":u.get_extra().as_str(),
        "user":u.get_login().as_str(),
        "host":u.get_host().as_str(),
        "password":u.get_pass().as_str(),
        "confirm":u.get_confirm().as_str()})
}
fn timestamp(seconds: u64) -> String {
    format!("{:02}:{:02}", seconds / 60, seconds % 60)
}

fn activity(u: &Setup, seconds: u64, text: &str) {
    let line = format!("{}    {}", timestamp(seconds), text);
    let mut rows = vec![line];
    rows.extend(u.get_activity().iter().take(19).map(|s| s.to_string()));
    u.set_activity(strings(rows));
    u.set_quiet(0);
}

fn start(u: &Setup, p: Value) {
    let weak = u.as_weak();
    let live = u.get_live();
    let (tx, rx) = std::sync::mpsc::channel();
    let window = u.as_weak();
    u.on_respond(move |retry| {
        if let Some(u) = window.upgrade() {
            if !u.get_retryable() {
                return;
            }
            u.set_retryable(false);
            u.set_page(7);
            u.set_progress(
                if retry {
                    "Retrying with cached packages…"
                } else {
                    "Stopping and unmounting…"
                }
                .into(),
            );
            let _ = tx.send(retry);
        }
    });
    u.set_page(7);
    u.set_progress("Checking the installation plan…".into());
    u.set_pass("".into());
    u.set_repeat_pass("".into());
    u.set_unlock("".into());
    u.set_again("".into());
    std::thread::spawn(move || {
        let result = (|| -> Result<(), String> {
            let mut child = backend()
                .arg(if live { "install" } else { "simulate" })
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .spawn()
                .map_err(|e| e.to_string())?;
            let mut input = child.stdin.take().unwrap();
            writeln!(input, "{}", p).map_err(|e| e.to_string())?;
            drop(p);
            let started = std::time::Instant::now();
            let mut last = 0;
            let mut message = String::new();
            for line in BufReader::new(child.stdout.take().unwrap())
                .lines()
                .map_while(Result::ok)
            {
                if let Some((num, msg)) = line.split_once('|') {
                    let seconds = started.elapsed().as_secs();
                    if num == "retry" {
                        let reason = msg.to_string();
                        weak.upgrade_in_event_loop(move |u| {
                            u.set_page(9);
                            u.set_progress(reason.into());
                            u.set_retryable(true);
                        })
                        .map_err(|e| e.to_string())?;
                        let choice = if rx.recv().unwrap_or(false) {
                            "retry"
                        } else {
                            "stop"
                        };
                        writeln!(input, "{}", choice).map_err(|e| e.to_string())?;
                        continue;
                    }
                    if num == "tick" {
                        let quiet = (seconds - last) as i32;
                        let _ = weak.upgrade_in_event_loop(move |u| {
                            u.set_elapsed(format!("Elapsed  {}", timestamp(seconds)).into());
                            u.set_quiet(quiet);
                        });
                        continue;
                    }
                    last = seconds;
                    let n = if num == "log" {
                        -2
                    } else {
                        num.parse::<i32>().unwrap_or(-1)
                    };
                    if n == -1 {
                        message = msg.into();
                        continue;
                    }
                    let txt = msg.to_string();
                    let _ = weak.upgrade_in_event_loop(move |u| {
                        activity(&u, seconds, &txt);
                        if n >= 0 {
                            u.set_percent(n);
                            u.set_progress(txt.into());
                        }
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
    if n == 2 {
        let cap = u.get_sizes().row_data(u.get_disk() as usize).unwrap_or(0);
        let swap = u
            .get_swap()
            .split_whitespace()
            .next()
            .unwrap_or("")
            .parse::<i32>()
            .unwrap_or(0);
        if u.get_bios() && u.get_loader() == "systemd-boot" {
            return Err("BIOS needs GRUB. Choose Auto or GRUB.".into());
        }
        if u.get_crypto() && swap > 0 {
            return Err("Choose ZRAM or None for encrypted root.".into());
        }
        let available = cap - 2 - swap;
        if available < 8 {
            return Err("Need 10 GiB for installation. Reduce disk swap.".into());
        }
        if u.get_split_home() {
            let size = u.get_root_size().parse::<i32>().unwrap_or(0);
            if available < 9 {
                return Err("Reduce swap or use Automatic.".into());
            }
            if size < 8 || size > available - 1 {
                return Err(format!(
                    "Root size must be 8–{} GiB, leaving room for /home.",
                    available - 1
                ));
            }
        }
        u.set_protect_tab(false);
    }
    if n == 5 {
        if u.get_pass().contains(':') {
            u.set_protect_tab(false);
            return Err("Do not use a colon in the account password.".into());
        }
        if u.get_pass().chars().count() < 10 {
            u.set_protect_tab(false);
            return Err("Type at least 10 characters for your account.".into());
        }
        if u.get_pass() != u.get_repeat_pass() {
            u.set_protect_tab(false);
            return Err("Passwords do not match.".into());
        }
        if u.get_crypto() && (u.get_unlock().len() < 12 || u.get_unlock() != u.get_again()) {
            u.set_protect_tab(true);
            return Err("Enter the same disk passphrase twice (at least 12 characters).".into());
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
        let disk = p["label"]
            .as_str()
            .unwrap_or("")
            .split_whitespace()
            .next()
            .unwrap_or("");
        let required = if u.get_alongside() {
            format!("ADD {disk}")
        } else {
            disk.to_string()
        };
        if u.get_live() && (disk.is_empty() || u.get_confirm().as_str() != required) {
            return Err(format!("Type {required} to confirm this disk."));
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
    let (live, shot) = match args.get(1).map(String::as_str) {
        None => (true, false),
        Some("--install") if args.len() == 2 => (true, false),
        Some("--preview") if args.len() == 2 => (false, false),
        Some("--render") if args.len() >= 4 => (false, true),
        _ => {
            eprintln!("Usage: arch-setup [--install | --preview | --render WIDTH HEIGHT]");
            std::process::exit(2);
        }
    };
    let mut win = None;
    if shot {
        use slint::platform::software_renderer::*;
        let w = MinimalSoftwareWindow::new(RepaintBufferType::NewBuffer);
        slint::platform::set_platform(Box::new(Head(w.clone()))).unwrap();
        win = Some(w);
    }
    let u = Setup::new()?;
    u.set_live(live);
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
    u.on_disk_title(|text| {
        let mut words = text.split_whitespace().collect::<Vec<_>>();
        if words.get(3).is_some_and(|tag| tag.starts_with("GPT+")) {
            words[3] = "free";
        }
        words.join("  ").into()
    });
    let weak = u.as_weak();
    u.on_change_mode(move || {
        if let Some(u) = weak.upgrade() {
            u.set_alongside(!u.get_alongside());
            u.set_confirm("".into());
            scan(&u);
        }
    });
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
        if width != 1440 || height != 900 {
            u.set_pass("sample12345".into());
        }
        u.set_repeat_pass(u.get_pass());
        if args.iter().any(|a| a == "luma") {
            u.set_desktop(3);
        }
        if args.iter().any(|a| a == "append") {
            u.invoke_change_mode();
        }
        u.set_disk(0);
        if args.iter().any(|a| a == "split") {
            u.set_split_home(true);
            u.set_swap("4 GiB".into());
        }
        if args.iter().any(|a| a == "encrypted") {
            u.set_crypto(true);
            u.set_unlock("testonly-12345".into());
            u.set_again(u.get_unlock());
        }
        for i in 0..8 {
            if i == 7 {
                u.set_page(7);
                u.set_live(true);
                u.set_status("Connected".into());
                u.set_online(true);
                u.set_percent(25);
                u.set_progress("Downloading and installing the selected packages…".into());
                u.set_elapsed("Elapsed  03:42".into());
                for (time, line) in [
                    (12, "Checking repository packages"),
                    (21, "Creating partitions"),
                    (25, "Formatting and mounting filesystems"),
                    (32, "Retrieving packages…"),
                    (85, "Downloading linux-firmware"),
                    (170, "Checking package integrity"),
                    (184, "Loading package files"),
                    (196, "Installing glibc"),
                    (202, "Installing systemd"),
                    (215, "Installing linux"),
                    (220, "Installing linux-firmware"),
                ] {
                    activity(&u, time, line);
                }
                u.set_quiet(2);
            }
            assert_eq!(u.get_page(), i);
            if i == 7 && args.iter().any(|a| a == "retry") {
                u.set_page(9);
                u.set_progress(
                    "Mirror timed out. Retry reuses cached packages and keeps your partitions."
                        .into(),
                );
                u.set_retryable(true);
            }
            let mut b = vec![slint::Rgb8Pixel::default(); width * height];
            w.request_redraw();
            w.draw_if_needed(|r| {
                r.render(&mut b, width);
            });
            if i == 5 && width == 1440 && height == 900 {
                use slint::platform::{PointerEventButton as Btn, WindowEvent as Ev};
                for y in if u.get_crypto() {
                    [545., 617.]
                } else {
                    [520., 592.]
                } {
                    let position = slint::LogicalPosition::new(415., y);
                    w.dispatch_event(Ev::PointerPressed {
                        position,
                        button: Btn::Left,
                    });
                    w.dispatch_event(Ev::PointerReleased {
                        position,
                        button: Btn::Left,
                    });
                    for c in "q\u{8}1a!bcD12345".chars() {
                        let text: SharedString = c.to_string().into();
                        w.dispatch_event(Ev::KeyPressed { text: text.clone() });
                        w.dispatch_event(Ev::KeyReleased { text });
                        w.draw_if_needed(|r| {
                            r.render(&mut b, width);
                        });
                    }
                }
                assert_eq!(u.get_pass().as_str(), "1a!bcD12345");
                assert_eq!(u.get_repeat_pass(), u.get_pass());
            }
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
