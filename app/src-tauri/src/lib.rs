//! podcastz desktop shell: runs the `podcastz` CLI (the sidecar) per task and streams its JSON lines
//! to the UI, launches the user's own AI session in a podcast's folder, and marks the app as running in
//! `<workspace>/.podcastz/app.json` so the session's tools know the app is there.
//! The app never calls a language model and never sees API key values (it passes them to the CLI on stdin).

use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::{Arc, Mutex};

use serde::Serialize;
use tauri::{Emitter, Manager, State};

mod secrets;

#[cfg(windows)]
use std::os::windows::process::CommandExt;
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;
#[cfg(windows)]
const CREATE_NEW_CONSOLE: u32 = 0x0000_0010;

#[derive(Default)]
struct Jobs {
    next: AtomicU32,
    children: Mutex<HashMap<u32, Arc<Mutex<Child>>>>,
}

#[derive(Default)]
struct Presence(Mutex<Option<PathBuf>>);

/// A podcast folder passed on the command line (`podcastz-app <folder>`, or `podcastz open <folder>`),
/// taken once by the UI at startup; later launches forward their folder as an `open-project` event.
#[derive(Default)]
struct StartupProject(Mutex<Option<String>>);

fn project_arg(args: &[String]) -> Option<String> {
    args.iter().skip(1).find(|a| !a.starts_with('-')).map(|a| {
        let p = PathBuf::from(a);
        p.canonicalize().map(|c| c.display().to_string().trim_start_matches(r"\\?\").to_string()).unwrap_or_else(|_| a.clone())
    })
}

#[tauri::command]
fn startup_project(start: State<'_, StartupProject>) -> Option<String> {
    start.0.lock().unwrap().take()
}

#[derive(Clone, Serialize)]
struct JobEvent {
    id: u32,
    line: Option<String>,
    stderr: Option<String>,
    done: bool,
    code: Option<i32>,
}

/// Set on every process the app starts; an app instance that finds it exits at once.
/// Guards against the app ever running itself instead of the CLI (that once spawned windows without end).
const CHILD_MARKER: &str = "PODCASTZ_SPAWNED_BY_APP";

fn same_file(a: &std::path::Path, b: &std::path::Path) -> bool {
    match (a.canonicalize(), b.canonicalize()) {
        (Ok(x), Ok(y)) => x == y,
        _ => false,
    }
}

/// Windows GUI-subsystem executable (a desktop app, never the console CLI). Reads the PE header only.
#[cfg(windows)]
fn is_gui_exe(p: &std::path::Path) -> bool {
    use std::io::{Read, Seek, SeekFrom};
    let read = || -> std::io::Result<u16> {
        let mut f = std::fs::File::open(p)?;
        let mut b4 = [0u8; 4];
        f.seek(SeekFrom::Start(0x3C))?;
        f.read_exact(&mut b4)?;
        let pe = u32::from_le_bytes(b4) as u64;
        let mut b2 = [0u8; 2];
        f.seek(SeekFrom::Start(pe + 0x5C))?; // PE signature (4) + file header (20) + Subsystem offset (68)
        f.read_exact(&mut b2)?;
        Ok(u16::from_le_bytes(b2))
    };
    matches!(read(), Ok(2)) // IMAGE_SUBSYSTEM_WINDOWS_GUI
}
#[cfg(not(windows))]
fn is_gui_exe(_: &std::path::Path) -> bool {
    false
}

/// Whether `candidate` may be run as the CLI: not the app itself, not anything inside the app's own
/// folder tree (on Windows `cargo run` puts `target/debug/deps` first on PATH, and an old build of
/// the app named `podcastz.exe` lying there once started itself without end), and not a GUI program.
fn acceptable_cli(candidate: &std::path::Path, me: Option<&std::path::Path>) -> bool {
    if !candidate.is_file() || is_gui_exe(candidate) {
        return false;
    }
    let Some(me) = me else { return true };
    if same_file(candidate, me) {
        return false;
    }
    let home = me.parent().map(|d| d.canonicalize().unwrap_or_else(|_| d.to_path_buf()));
    let cand = candidate.canonicalize().unwrap_or_else(|_| candidate.to_path_buf());
    home.is_none_or(|h| !cand.starts_with(h))
}

/// The app's resource folder, set at startup; release builds bundle the frozen CLI there
/// (`podcastz-cli/`, a PyInstaller one-folder build: it starts in ~0.2 s, a one-file build in ~0.9 s,
/// and the app runs the CLI every few seconds).
static RESOURCE_DIR: std::sync::OnceLock<PathBuf> = std::sync::OnceLock::new();

fn bundled_cli() -> Option<PathBuf> {
    let name = if cfg!(windows) { "podcastz-cli.exe" } else { "podcastz-cli" };
    let p = RESOURCE_DIR.get()?.join("podcastz-cli").join(name);
    (p.is_file() && !is_gui_exe(&p)).then_some(p)
}

/// The CLI: $PODCASTZ_CLI, the bundled sidecar (release builds), or `podcastz` on PATH (outside the
/// app's own folder). Never a bare name: on Windows that would search the app's own folder first.
fn cli_path() -> Result<PathBuf, String> {
    let me = std::env::current_exe().ok();
    if let Ok(p) = std::env::var("PODCASTZ_CLI") {
        let p = PathBuf::from(p);
        return if p.is_file() && !is_gui_exe(&p) && me.as_deref().is_none_or(|m| !same_file(&p, m)) {
            Ok(p)
        } else {
            Err(format!("PODCASTZ_CLI ({}) is not the podcastz CLI", p.display()))
        };
    }
    if let Some(sidecar) = bundled_cli() {
        return Ok(sidecar);
    }
    let exe_name = if cfg!(windows) { "podcastz.exe" } else { "podcastz" };
    let path = std::env::var_os("PATH").unwrap_or_default();
    std::env::split_paths(&path)
        .map(|dir| dir.join(exe_name))
        .find(|p| acceptable_cli(p, me.as_deref()))
        .ok_or_else(|| "podcastz CLI not found: install it (see Help) or set PODCASTZ_CLI".into())
}

fn cli_command(args: &[String], cwd: Option<&str>) -> Result<Command, String> {
    let mut cmd = Command::new(cli_path()?);
    cmd.env(CHILD_MARKER, "1");
    cmd.arg("--json").args(args);
    if let Some(dir) = cwd {
        cmd.current_dir(dir);
    }
    cmd.env("PYTHONIOENCODING", "utf-8");
    cmd.env("PATH", child_path());
    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);
    Ok(cmd)
}

/// PATH for the CLI and the tool lookup: the app's own PATH plus the user's and the machine's PATH as
/// stored right now. An app started by an installer, an updater restart or before ffmpeg was
/// installed inherits an outdated PATH and would not find ffmpeg/ffprobe otherwise.
fn child_path() -> std::ffi::OsString {
    let own = std::env::var_os("PATH").unwrap_or_default();
    let mut dirs: Vec<PathBuf> = std::env::split_paths(&own).collect();
    for dir in stored_path_dirs() {
        if !dirs.iter().any(|d| d.as_os_str().eq_ignore_ascii_case(dir.as_os_str())) {
            dirs.push(dir);
        }
    }
    std::env::join_paths(dirs).unwrap_or(own)
}

#[cfg(windows)]
fn stored_path_dirs() -> Vec<PathBuf> {
    use windows_sys::Win32::System::Registry::{RegGetValueW, HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, RRF_RT_REG_EXPAND_SZ, RRF_RT_REG_SZ};
    let wide = |s: &str| s.encode_utf16().chain(std::iter::once(0)).collect::<Vec<u16>>();
    let read = |root, key: &str| -> Option<String> {
        let (key, name) = (wide(key), wide("Path"));
        let mut size: u32 = 0;
        let flags = RRF_RT_REG_SZ | RRF_RT_REG_EXPAND_SZ;
        // SAFETY: plain registry reads into a buffer of the size the first call reports
        unsafe {
            if RegGetValueW(root, key.as_ptr(), name.as_ptr(), flags, std::ptr::null_mut(), std::ptr::null_mut(), &mut size) != 0 {
                return None;
            }
            let mut buf = vec![0u16; (size as usize).div_ceil(2) + 1];
            size = (buf.len() * 2) as u32;
            if RegGetValueW(root, key.as_ptr(), name.as_ptr(), flags, std::ptr::null_mut(), buf.as_mut_ptr().cast(), &mut size) != 0 {
                return None;
            }
            let len = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
            Some(String::from_utf16_lossy(&buf[..len]))
        }
    };
    [read(HKEY_CURRENT_USER, "Environment"),
     read(HKEY_LOCAL_MACHINE, "SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment")]
        .into_iter().flatten()
        .flat_map(|p| std::env::split_paths(&p).collect::<Vec<_>>())
        .filter(|d| !d.as_os_str().is_empty())
        .collect()
}

#[cfg(not(windows))]
fn stored_path_dirs() -> Vec<PathBuf> {
    Vec::new()
}

/// Run a short CLI command and return its stdout (JSON). `stdin` carries secrets such as API keys.
#[tauri::command]
async fn cli(args: Vec<String>, cwd: Option<String>, stdin: Option<String>) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut cmd = cli_command(&args, cwd.as_deref())?;
        cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped());
        let mut child = cmd.spawn().map_err(|e| format!("cannot start podcastz CLI: {e}"))?;
        if let (Some(mut pipe), Some(input)) = (child.stdin.take(), stdin) {
            pipe.write_all(input.as_bytes()).map_err(|e| e.to_string())?;
        }
        let output = child.wait_with_output().map_err(|e| e.to_string())?;
        let out = String::from_utf8_lossy(&output.stdout).to_string();
        if output.status.success() || output.status.code() == Some(1) {
            Ok(out)
        } else {
            let err = String::from_utf8_lossy(&output.stderr);
            Err(if out.trim().is_empty() { err.trim().to_string() } else { out })
        }
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Start a long CLI task (build, sample, publish); its JSON lines arrive as `job` events.
#[tauri::command]
fn start_job(app: tauri::AppHandle, jobs: State<'_, Jobs>, args: Vec<String>, cwd: Option<String>) -> Result<u32, String> {
    let id = jobs.next.fetch_add(1, Ordering::SeqCst) + 1;
    let mut cmd = cli_command(&args, cwd.as_deref())?;
    cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    let mut child = cmd.spawn().map_err(|e| format!("cannot start podcastz CLI: {e}"))?;
    let stdout = child.stdout.take().ok_or("no stdout")?;
    let stderr = child.stderr.take().ok_or("no stderr")?;
    let child = Arc::new(Mutex::new(child));
    jobs.children.lock().unwrap().insert(id, child.clone());

    let app_err = app.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            let _ = app_err.emit("job", JobEvent { id, line: None, stderr: Some(line), done: false, code: None });
        }
    });
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let _ = app.emit("job", JobEvent { id, line: Some(line), stderr: None, done: false, code: None });
        }
        let code = child.lock().unwrap().wait().ok().and_then(|s| s.code());
        app.state::<Jobs>().children.lock().unwrap().remove(&id);
        let _ = app.emit("job", JobEvent { id, line: None, stderr: None, done: true, code });
    });
    Ok(id)
}

#[tauri::command]
fn cancel_job(jobs: State<'_, Jobs>, id: u32) -> Result<(), String> {
    if let Some(child) = jobs.children.lock().unwrap().get(&id) {
        child.lock().unwrap().kill().map_err(|e| e.to_string())?;
    }
    Ok(())
}

/// Where each TTS key comes from (never the value): "store", an environment variable name, or none.
#[tauri::command]
fn key_status() -> serde_json::Value {
    serde_json::json!({ "store": true, "keys": secrets::status() })
}

/// Store a key in the OS credential store (the same entry the CLI reads).
#[tauri::command]
fn key_set(provider: String, value: String) -> Result<(), String> {
    secrets::set(&provider, &value)
}

#[tauri::command]
fn key_delete(provider: String) -> Result<bool, String> {
    secrets::delete(&provider)
}

/// Mark the app as running in the workspace (and clear the previous workspace).
#[tauri::command]
fn set_workspace(presence: State<'_, Presence>, workspace: Option<String>) -> Result<(), String> {
    let mut current = presence.0.lock().unwrap();
    if let Some(old) = current.take() {
        let _ = std::fs::remove_file(old.join(".podcastz").join("app.json"));
    }
    if let Some(ws) = workspace {
        let dir = PathBuf::from(&ws).join(".podcastz");
        std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
        let info = serde_json::json!({
            "pid": std::process::id(),
            "version": env!("CARGO_PKG_VERSION"),
            "started": std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0),
        });
        std::fs::write(dir.join("app.json"), info.to_string()).map_err(|e| e.to_string())?;
        *current = Some(PathBuf::from(ws));
    }
    Ok(())
}

/// Let the webview play one episode: an audio file inside a podcast project folder (one with
/// `podcast.json`, in the workspace or elsewhere) becomes readable through the asset protocol.
/// The scope starts empty; nothing else is exposed.
#[tauri::command]
fn allow_audio(app: tauri::AppHandle, path: String, project: String) -> Result<(), String> {
    let file = playable(&path, &project)?;
    app.asset_protocol_scope().allow_file(&file).map_err(|e| e.to_string())
}

const AUDIO_EXTENSIONS: [&str; 3] = ["mp3", "m4a", "wav"];

fn playable(path: &str, project: &str) -> Result<PathBuf, String> {
    let file = PathBuf::from(path).canonicalize().map_err(|e| format!("{path}: {e}"))?;
    let root = project_root(project)?;
    let audio = file.extension().and_then(|e| e.to_str())
        .is_some_and(|e| AUDIO_EXTENSIONS.iter().any(|a| a.eq_ignore_ascii_case(e)));
    if !audio || !file.starts_with(&root) {
        return Err("only audio files inside the podcast project can be played".into());
    }
    Ok(file)
}

fn project_root(project: &str) -> Result<PathBuf, String> {
    let root = PathBuf::from(project).canonicalize().map_err(|e| format!("{project}: {e}"))?;
    if !root.join("podcast.json").is_file() {
        return Err(format!("{project} is not a podcast project"));
    }
    Ok(root)
}

/// A cheap fingerprint of a podcast's scripts and source list, polled by the app to notice
/// changes made by an AI session or an editor: `text/*.md` → [modified ms, size], and the
/// modification time of `sources/index.json`. Reads only metadata, never runs the CLI.
#[tauri::command]
fn project_stamp(project: String) -> Result<serde_json::Value, String> {
    let root = project_root(&project)?;
    Ok(stamp_of(&root))
}

fn modified_ms(m: &std::fs::Metadata) -> u64 {
    m.modified().ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
        .map(|d| d.as_millis() as u64).unwrap_or(0)
}

fn stamp_of(root: &std::path::Path) -> serde_json::Value {
    let mut scripts = serde_json::Map::new();
    if let Ok(entries) = std::fs::read_dir(root.join("text")) {
        for e in entries.flatten() {
            let name = e.file_name().to_string_lossy().to_string();
            if !name.ends_with(".md") {
                continue;
            }
            if let Ok(m) = e.metadata() {
                scripts.insert(name, serde_json::json!([modified_ms(&m), m.len()]));
            }
        }
    }
    let sources = std::fs::metadata(root.join("sources").join("index.json")).map(|m| modified_ms(&m)).unwrap_or(0);
    serde_json::json!({ "scripts": scripts, "sources": sources })
}

/// markdownz, the maintainer's Markdown viewer, if it is installed: `$MARKDOWNZ_APP`, the usual
/// install folders, or PATH.
#[tauri::command]
fn markdownz_app() -> Option<String> {
    find_markdownz().map(|p| p.display().to_string())
}

fn find_markdownz() -> Option<PathBuf> {
    if let Some(p) = std::env::var_os("MARKDOWNZ_APP").map(PathBuf::from).filter(|p| p.exists()) {
        return Some(p);
    }
    let mut candidates = Vec::new();
    if cfg!(windows) {
        for var in ["ProgramFiles", "LOCALAPPDATA"] {
            if let Some(base) = std::env::var_os(var).map(PathBuf::from) {
                let base = if var == "LOCALAPPDATA" { base.join("Programs") } else { base };
                candidates.push(base.join("Markdownz").join("markdownz.exe"));
                candidates.push(base.join("markdownz").join("markdownz.exe"));
            }
        }
    } else if cfg!(target_os = "macos") {
        candidates.push(PathBuf::from("/Applications/Markdownz.app"));
        candidates.push(PathBuf::from("/Applications/markdownz.app"));
    }
    candidates.into_iter().find(|p| p.exists()).or_else(|| on_path("markdownz"))
}

/// Open a Markdown file of a podcast project in markdownz.
#[tauri::command]
fn open_in_markdownz(path: String, project: String) -> Result<(), String> {
    let root = project_root(&project)?;
    let file = PathBuf::from(&path).canonicalize().map_err(|e| format!("{path}: {e}"))?;
    // the project folder, or the repository it lives in (a client project's own docs used as sources)
    let repo = root.ancestors().find(|d| d.join(".git").exists()).map(PathBuf::from);
    if !file.starts_with(&root) && !repo.is_some_and(|r| file.starts_with(r)) {
        return Err("only files inside the podcast project or its repository can be opened".into());
    }
    let app = find_markdownz().ok_or("markdownz is not installed")?;
    let mut cmd = if cfg!(target_os = "macos") && app.extension().is_some_and(|e| e == "app") {
        let mut c = Command::new("open");
        c.arg("-a").arg(&app);
        c
    } else {
        Command::new(&app)
    };
    cmd.arg(&file).env_remove(CHILD_MARKER).spawn().map(|_| ()).map_err(|e| e.to_string())
}

fn on_path(name: &str) -> Option<PathBuf> {
    let file = if cfg!(windows) { format!("{name}.exe") } else { name.to_string() };
    std::env::split_paths(&child_path()).map(|d| d.join(&file)).find(|p| p.is_file())
}

/// What the Help page shows under "Setup check": app version, the CLI and its version, ffmpeg.
#[tauri::command]
async fn diagnostics() -> serde_json::Value {
    tauri::async_runtime::spawn_blocking(|| {
        let cli = cli_path();
        let cli_version = cli.as_ref().ok().and_then(|p| {
            let mut cmd = Command::new(p);
            cmd.env(CHILD_MARKER, "1").arg("--version");
            #[cfg(windows)]
            cmd.creation_flags(CREATE_NO_WINDOW);
            cmd.output().ok().filter(|o| o.status.success())
                .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        });
        serde_json::json!({
            "app_version": env!("CARGO_PKG_VERSION"),
            "os": std::env::consts::OS,
            "arch": std::env::consts::ARCH,
            "cli": cli.as_ref().ok().map(|p| p.display().to_string()),
            "cli_error": cli.err(),
            "cli_version": cli_version,
            "ffmpeg": on_path("ffmpeg").map(|p| p.display().to_string()),
            "ffprobe": on_path("ffprobe").map(|p| p.display().to_string()),
        })
    })
    .await
    .unwrap_or_else(|e| serde_json::json!({ "error": e.to_string() }))
}

/// Name of the terminal window of a podcast's AI session: `podcastz-<folder>`, plain characters only.
fn session_window(folder: &std::path::Path) -> String {
    let name: String = folder.file_name().map(|n| n.to_string_lossy().to_lowercase()).unwrap_or_default()
        .chars().map(|c| if c.is_ascii_alphanumeric() { c } else { '-' }).collect();
    format!("podcastz-{name}")
}

/// Windows Terminal: on the PATH as stored right now, not only the app's own (an app started by the installer
/// has the machine's PATH only). `wt.exe` is an app execution alias, which `is_file` cannot follow.
#[cfg(windows)]
fn find_terminal() -> Option<PathBuf> {
    std::env::split_paths(&child_path()).map(|d| d.join("wt.exe")).find(|p| p.symlink_metadata().is_ok())
}

/// Without Windows Terminal: PowerShell in a console window of its own.
#[cfg(windows)]
fn start_in_console(dir: &std::path::Path, window: &str, command: &str) -> Result<(), String> {
    Command::new("powershell.exe")
        .args(["-NoExit", "-Command", &format!("$Host.UI.RawUI.WindowTitle = '{window}'; {command}")])
        .current_dir(dir).env("PATH", child_path()).creation_flags(CREATE_NEW_CONSOLE)
        .spawn().map(|_| ()).map_err(|e| e.to_string())
}

/// Open the AI session of one podcast in the podcast's folder, in a PowerShell window of its own: focus that
/// window, or start the client there (`continue_previous` → `claude --continue`, otherwise a new session
/// with a first prompt).
#[tauri::command]
fn open_session(folder: String, focus_only: bool, continue_previous: bool, client: Option<String>) -> Result<String, String> {
    let dir = std::path::Path::new(&folder);
    if !dir.join("podcast.json").is_file() {
        return Err(format!("{folder} is not a podcast folder"));
    }
    let window = session_window(dir);
    let client = client.filter(|c| !c.trim().is_empty()).unwrap_or_else(|| "claude".into());
    let command = if continue_previous { format!("{client} --continue") } else { format!("{client} '/podcastz:prepare'") };
    #[cfg(windows)]
    {
        let wt = find_terminal();
        if focus_only {
            let wt = wt.ok_or("Windows Terminal not found; switch to the session window yourself")?;
            Command::new(wt).args(["-w", &window, "focus-tab", "-t", "0"]).spawn().map_err(|e| e.to_string())?;
            return Ok("focused".into());
        }
        if let Some(wt) = wt {
            // a bare `;` separates commands of wt
            Command::new(wt)
                .args(["-w", &window, "new-tab", "--title", &window, "--suppressApplicationTitle",
                       "-d", &folder.replace(';', "\\;"),
                       "powershell.exe", "-NoExit", "-Command", &command.replace(';', "\\;")])
                .env("PATH", child_path()).spawn().map_err(|e| e.to_string())?;
        } else {
            start_in_console(dir, &window, &command)?;
        }
        Ok("started".into())
    }
    #[cfg(not(windows))]
    {
        let _ = (window, focus_only);
        Err(format!("Open a terminal in {folder} and run `{command}` (automatic launch is Windows-only for now)"))
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    if std::env::var_os(CHILD_MARKER).is_some() {
        // Started by the app as if it were the CLI: refuse instead of opening another window.
        eprintln!("podcastz-app was started as a child of itself; exiting");
        std::process::exit(3);
    }
    tauri::Builder::default()
        // The first plugin: a second launch only focuses the running window.
        .plugin(tauri_plugin_single_instance::init(|app, args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
            if let Some(dir) = project_arg(&args) {
                let _ = app.emit("open-project", dir);
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_store::Builder::default().build())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .manage(Jobs::default())
        .manage(Presence::default())
        .manage(StartupProject(Mutex::new(project_arg(&std::env::args().collect::<Vec<_>>()))))
        .setup(|app| {
            if let Ok(dir) = app.path().resource_dir() {
                let _ = RESOURCE_DIR.set(dir);
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            cli, start_job, cancel_job, set_workspace, open_session, key_status, key_set, key_delete, diagnostics,
            allow_audio, startup_project, project_stamp, markdownz_app, open_in_markdownz
        ])
        .build(tauri::generate_context!())
        .expect("error while building podcastz")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                if let Some(ws) = app.state::<Presence>().0.lock().unwrap().take() {
                    let _ = std::fs::remove_file(ws.join(".podcastz").join("app.json"));
                }
                for (_, child) in app.state::<Jobs>().children.lock().unwrap().drain() {
                    let _ = child.lock().unwrap().kill();
                }
            }
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Opens a real window for a moment: `cargo test console_window -- --ignored`.
    #[cfg(windows)]
    #[test]
    #[ignore]
    fn console_window_runs_in_the_podcast_folder() {
        let dir = std::env::temp_dir().join(format!("podcastz console {}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        start_in_console(&dir, "podcastz-test", "Set-Content seen.txt $Host.UI.RawUI.WindowTitle; exit").unwrap();
        let seen = dir.join("seen.txt");
        let got = (0..100).find_map(|_| {
            std::thread::sleep(std::time::Duration::from_millis(200));
            std::fs::read_to_string(&seen).ok().filter(|t| !t.trim().is_empty())
        });
        assert_eq!(got.as_deref().map(str::trim), Some("podcastz-test"));
        std::thread::sleep(std::time::Duration::from_millis(500));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn each_podcast_has_its_own_session_window() {
        let name = |p: &str| session_window(std::path::Path::new(p));
        assert_eq!(name("podcasts/how-dns-works"), "podcastz-how-dns-works");
        assert_eq!(name("podcasts/A b;c'"), "podcastz-a-b-c-");
    }

    #[test]
    fn cli_never_from_the_apps_own_folder() {
        let dir = std::env::temp_dir().join(format!("podcastz-cli-test-{}", std::process::id()));
        let deps = dir.join("deps");
        std::fs::create_dir_all(&deps).unwrap();
        let me = dir.join("podcastz-app.exe");
        let inside = deps.join("podcastz.exe");
        std::fs::write(&me, b"x").unwrap();
        std::fs::write(&inside, b"x").unwrap();
        let outside_dir = std::env::temp_dir().join(format!("podcastz-cli-test-out-{}", std::process::id()));
        std::fs::create_dir_all(&outside_dir).unwrap();
        let outside = outside_dir.join("podcastz.exe");
        std::fs::write(&outside, b"x").unwrap();
        assert!(!acceptable_cli(&me, Some(&me)), "the app itself");
        assert!(!acceptable_cli(&inside, Some(&me)), "an old build under the app's folder");
        assert!(acceptable_cli(&outside, Some(&me)), "an installed CLI elsewhere");
        let _ = std::fs::remove_dir_all(&dir);
        let _ = std::fs::remove_dir_all(&outside_dir);
    }

    #[test]
    fn only_audio_inside_a_project_is_playable() {
        let base = std::env::temp_dir().join(format!("podcastz-play-test-{}", std::process::id()));
        let proj = base.join("how-dns-works");
        std::fs::create_dir_all(proj.join("audio")).unwrap();
        std::fs::write(proj.join("podcast.json"), b"{}").unwrap();
        std::fs::write(proj.join("audio").join("01.mp3"), b"x").unwrap();
        std::fs::write(proj.join("BRIEF.md"), b"x").unwrap();
        std::fs::write(base.join("other.mp3"), b"x").unwrap();
        let p = proj.to_str().unwrap();
        assert!(playable(proj.join("audio").join("01.mp3").to_str().unwrap(), p).is_ok());
        assert!(playable(proj.join("BRIEF.md").to_str().unwrap(), p).is_err(), "not audio");
        assert!(playable(base.join("other.mp3").to_str().unwrap(), p).is_err(), "outside the project");
        assert!(playable(base.join("other.mp3").to_str().unwrap(), base.to_str().unwrap()).is_err(), "no podcast.json");
        let _ = std::fs::remove_dir_all(&base);
    }

    #[cfg(windows)]
    #[test]
    fn stamp_changes_when_a_script_changes() {
        let dir = std::env::temp_dir().join(format!("podcastz-stamp-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(dir.join("text")).unwrap();
        std::fs::write(dir.join("podcast.json"), "{}").unwrap();
        std::fs::write(dir.join("text").join("01-a.md"), "A: one").unwrap();
        std::fs::write(dir.join("text").join("notes.txt"), "x").unwrap();
        let before = project_stamp(dir.display().to_string()).unwrap();
        assert_eq!(before["scripts"].as_object().unwrap().len(), 1);
        std::fs::write(dir.join("text").join("01-a.md"), "A: one, changed").unwrap();
        let after = project_stamp(dir.display().to_string()).unwrap();
        assert_ne!(before["scripts"]["01-a.md"], after["scripts"]["01-a.md"]);
        assert!(project_stamp(dir.join("text").display().to_string()).is_err());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn child_path_keeps_the_own_path_first() {
        let own: Vec<PathBuf> = std::env::split_paths(&std::env::var_os("PATH").unwrap_or_default()).collect();
        let merged: Vec<PathBuf> = std::env::split_paths(&child_path()).collect();
        assert_eq!(&merged[..own.len()], &own[..]);
        #[cfg(windows)]
        assert!(merged.len() >= own.len() && !stored_path_dirs().is_empty());
    }

    #[test]
    fn gui_programs_are_not_the_cli() {
        // notepad is a GUI program; cmd is a console one
        let win = std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into());
        assert!(is_gui_exe(&PathBuf::from(&win).join("notepad.exe")));
        assert!(!is_gui_exe(&PathBuf::from(&win).join("System32").join("cmd.exe")));
    }

    /// The app shows release notes from CHANGELOG.md; every released version needs an entry.
    #[test]
    fn changelog_has_current_version() {
        let changelog = include_str!("../../../CHANGELOG.md");
        let heading = format!("## {} ", env!("CARGO_PKG_VERSION"));
        assert!(changelog.lines().any(|l| l.starts_with(&heading)), "CHANGELOG.md has no '{heading}…' entry");
    }

    #[test]
    fn versions_agree() {
        let conf: serde_json::Value = serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        let pkg: serde_json::Value = serde_json::from_str(include_str!("../../package.json")).unwrap();
        let v = env!("CARGO_PKG_VERSION");
        assert_eq!(conf["version"], v);
        assert_eq!(pkg["version"], v);
        // the bundled CLI carries the same version (scripts/bump-version.mjs sets all of them)
        let pyproject = include_str!("../../../core/pyproject.toml");
        assert!(pyproject.lines().any(|l| l == format!("version = \"{v}\"")), "core/pyproject.toml");
        let init = include_str!("../../../core/src/podcastz/__init__.py");
        assert!(init.contains(&format!("__version__ = '{v}'")), "core/src/podcastz/__init__.py");
    }
}
