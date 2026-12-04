use serde::Serialize;
use std::collections::VecDeque;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};
use tauri::menu::{MenuBuilder, SubmenuBuilder};
use tauri::{AppHandle, Manager, RunEvent, State, Url};

const DEFAULT_START_PORT: u16 = 8000;
const MAX_LOG_LINES: usize = 200;

#[derive(Debug, Clone, Serialize)]
pub struct EngineStatus {
    pub state: String, // "starting" | "ready" | "error"
    pub base_url: String,
    pub port: u16,
    pub error: Option<String>,
}

struct BackendInner {
    child: Option<Child>,
    port: u16,
    state: String,
    error: Option<String>,
    logs: VecDeque<String>,
    workspace_dir: PathBuf,
    zoom: f64,
}

#[derive(Clone)]
pub struct BackendState {
    inner: Arc<Mutex<BackendInner>>,
}

impl BackendState {
    fn new(workspace_dir: PathBuf) -> Self {
        Self {
            inner: Arc::new(Mutex::new(BackendInner {
                child: None,
                port: DEFAULT_START_PORT,
                state: "starting".to_string(),
                error: None,
                logs: VecDeque::with_capacity(MAX_LOG_LINES),
                workspace_dir,
                zoom: 1.0,
            })),
        }
    }

    fn status(&self) -> EngineStatus {
        let g = self.inner.lock().unwrap();
        EngineStatus {
            state: g.state.clone(),
            base_url: format!("http://127.0.0.1:{}", g.port),
            port: g.port,
            error: g.error.clone(),
        }
    }

    fn logs_text(&self) -> String {
        let g = self.inner.lock().unwrap();
        if g.logs.is_empty() {
            "(No engine logs yet.)".to_string()
        } else {
            g.logs.iter().cloned().collect::<Vec<_>>().join("\n")
        }
    }

    fn stop(&self) {
        let mut g = self.inner.lock().unwrap();
        if let Some(mut child) = g.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    fn start_and_wait(&self, app: AppHandle) {
        let state_arc = self.inner.clone();
        thread::spawn(move || {
            let (workspace_dir, port) = {
                let mut g = state_arc.lock().unwrap();
                if let Some(mut old) = g.child.take() {
                    let _ = old.kill();
                    let _ = old.wait();
                }
                let p = find_free_port(DEFAULT_START_PORT);
                g.port = p;
                g.state = "starting".to_string();
                g.error = None;
                g.logs.clear();
                (g.workspace_dir.clone(), p)
            };

            let server_script = workspace_dir.join("server.py");
            if !server_script.exists() {
                let mut g = state_arc.lock().unwrap();
                g.state = "error".to_string();
                g.error = Some(format!(
                    "Could not locate server.py in {}",
                    workspace_dir.display()
                ));
                return;
            }

            let mut child_res = None;
            let mut last_err = String::new();
            let candidates: Vec<(String, Vec<&str>)> = if let Ok(custom) = std::env::var("ARCH_PYTHON") {
                vec![(custom, vec![])]
            } else if cfg!(target_os = "windows") {
                vec![
                    ("python".to_string(), vec![]),
                    ("py".to_string(), vec!["-3"]),
                    ("python3".to_string(), vec![]),
                ]
            } else {
                vec![
                    ("python3".to_string(), vec![]),
                    ("python".to_string(), vec![]),
                ]
            };

            for (bin, extra_args) in candidates {
                let mut cmd = Command::new(&bin);
                for a in extra_args {
                    cmd.arg(a);
                }
                cmd.arg(&server_script)
                    .arg(port.to_string())
                    .current_dir(&workspace_dir)
                    .env("HOST", "127.0.0.1")
                    .env("PORT", port.to_string())
                    .env("PYTHONUNBUFFERED", "1")
                    .stdout(Stdio::piped())
                    .stderr(Stdio::piped());

                #[cfg(target_os = "windows")]
                {
                    use std::os::windows::process::CommandExt;
                    cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW
                }

                match cmd.spawn() {
                    Ok(c) => {
                        child_res = Some(c);
                        break;
                    }
                    Err(err) => {
                        last_err = format!("{bin}: {err}");
                    }
                }
            }

            let Some(mut child) = child_res else {
                let mut g = state_arc.lock().unwrap();
                g.state = "error".to_string();
                g.error = Some(format!(
                    "Failed to launch Python backend server.py ({last_err}). Ensure Python 3 is installed on PATH."
                ));
                return;
            };

            if let Some(stdout) = child.stdout.take() {
                let logs_ref = state_arc.clone();
                thread::spawn(move || drain_pipe(stdout, logs_ref));
            }
            if let Some(stderr) = child.stderr.take() {
                let logs_ref = state_arc.clone();
                thread::spawn(move || drain_pipe(stderr, logs_ref));
            }

            {
                let mut g = state_arc.lock().unwrap();
                g.child = Some(child);
            }

            let deadline = Instant::now() + Duration::from_secs(90);
            while Instant::now() < deadline {
                let (current_port, exited) = {
                    let mut g = state_arc.lock().unwrap();
                    let ex = match g.child.as_mut() {
                        Some(c) => match c.try_wait() {
                            Ok(Some(status)) => Some(status.to_string()),
                            _ => None,
                        },
                        None => Some("stopped".to_string()),
                    };
                    (g.port, ex)
                };

                if let Some(code) = exited {
                    let mut g = state_arc.lock().unwrap();
                    g.state = "error".to_string();
                    let tail = g
                        .logs
                        .iter()
                        .rev()
                        .take(15)
                        .cloned()
                        .collect::<Vec<_>>()
                        .into_iter()
                        .rev()
                        .collect::<Vec<_>>()
                        .join("\n");
                    g.error = Some(format!("Engine exited unexpectedly ({code}):\n{tail}"));
                    return;
                }

                if probe_http_ready(current_port) {
                    {
                        let mut g = state_arc.lock().unwrap();
                        g.state = "ready".to_string();
                        g.error = None;
                    }
                    let target = format!("http://127.0.0.1:{current_port}/dashboard");
                    if let Some(win) = app.get_webview_window("main") {
                        if let Ok(url) = Url::parse(&target) {
                            let _ = win.navigate(url);
                        }
                    }
                    return;
                }

                thread::sleep(Duration::from_millis(300));
            }

            let mut g = state_arc.lock().unwrap();
            g.state = "error".to_string();
            g.error = Some(format!(
                "Timed out waiting for local Arch Agent engine on 127.0.0.1:{}",
                g.port
            ));
        });
    }
}

fn drain_pipe<R: Read>(pipe: R, state_arc: Arc<Mutex<BackendInner>>) {
    let reader = BufReader::new(pipe);
    for line in reader.lines().map_while(Result::ok) {
        let mut g = state_arc.lock().unwrap();
        if let Some(p) = extract_port_from_log(&line) {
            if p != g.port {
                g.port = p;
            }
        }
        if g.logs.len() >= MAX_LOG_LINES {
            g.logs.pop_front();
        }
        g.logs.push_back(line);
    }
}

fn extract_port_from_log(line: &str) -> Option<u16> {
    for prefix in ["http://localhost:", "http://127.0.0.1:"] {
        if let Some(idx) = line.find(prefix) {
            let rest = &line[idx + prefix.len()..];
            let digits: String = rest.chars().take_while(|c| c.is_ascii_digit()).collect();
            if let Ok(port) = digits.parse::<u16>() {
                if port > 0 {
                    return Some(port);
                }
            }
        }
    }
    None
}

fn find_free_port(start: u16) -> u16 {
    for candidate in start..start.saturating_add(100) {
        if TcpListener::bind(("127.0.0.1", candidate)).is_ok() {
            return candidate;
        }
    }
    TcpListener::bind(("127.0.0.1", 0))
        .and_then(|l| l.local_addr())
        .map(|a| a.port())
        .unwrap_or(start)
}

fn probe_http_ready(port: u16) -> bool {
    let addr = format!("127.0.0.1:{port}");
    let Ok(mut stream) = TcpStream::connect_timeout(
        &addr.parse().unwrap(),
        Duration::from_millis(750),
    ) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(1200)));
    let req = format!("GET /dashboard HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n");
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = [0u8; 64];
    match stream.read(&mut buf) {
        Ok(n) if n > 0 => {
            let head = String::from_utf8_lossy(&buf[..n]);
            head.starts_with("HTTP/1.1 200") || head.starts_with("HTTP/1.0 200") || head.starts_with("HTTP/1.1 30")
        }
        _ => false,
    }
}

fn resolve_workspace_dir() -> PathBuf {
    if let Ok(env_dir) = std::env::var("ARCH_AGENT_DIR") {
        let p = PathBuf::from(env_dir);
        if p.join("server.py").exists() {
            return p;
        }
    }

    if let Ok(cwd) = std::env::current_dir() {
        if cwd.join("server.py").exists() {
            return cwd;
        }
        if let Some(parent) = cwd.parent() {
            if parent.join("server.py").exists() {
                return parent.to_path_buf();
            }
        }
    }

    if let Ok(exe) = std::env::current_exe() {
        let mut cur: Option<&Path> = exe.parent();
        for _ in 0..6 {
            if let Some(dir) = cur {
                if dir.join("server.py").exists() {
                    return dir.to_path_buf();
                }
                cur = dir.parent();
            }
        }
    }

    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .map(Path::to_path_buf)
        .unwrap_or_else(|| PathBuf::from("."))
}

#[tauri::command]
fn get_engine_status(state: State<'_, BackendState>) -> EngineStatus {
    state.status()
}

#[tauri::command]
fn get_engine_logs(state: State<'_, BackendState>) -> String {
    state.logs_text()
}

#[tauri::command]
fn restart_engine(app: AppHandle, state: State<'_, BackendState>) {
    state.start_and_wait(app);
}

#[tauri::command]
fn switch_workspace(app: AppHandle, state: State<'_, BackendState>, path: String) {
    let status = state.status();
    let clean_path = if path.starts_with('/') { path } else { format!("/{path}") };
    let target = format!("{}{}", status.base_url, clean_path);
    if let Some(win) = app.get_webview_window("main") {
        if let Ok(url) = Url::parse(&target) {
            let _ = win.navigate(url);
        }
    }
}

pub fn run() {
    let workspace = resolve_workspace_dir();
    let backend = BackendState::new(workspace);
    let backend_for_exit = backend.clone();

    let app = tauri::Builder::default()
        .manage(backend.clone())
        .invoke_handler(tauri::generate_handler![
            get_engine_status,
            get_engine_logs,
            restart_engine,
            switch_workspace
        ])
        .setup(move |app| {
            let workspaces_menu = SubmenuBuilder::new(app, "Workspaces")
                .text("ws_dashboard", "Control Plane")
                .text("ws_demo", "Live Sandbox")
                .text("ws_docs", "API Docs")
                .separator()
                .text("app_quit", "Quit Arch Agent")
                .build()?;

            let view_menu = SubmenuBuilder::new(app, "View")
                .text("view_reload", "Reload")
                .separator()
                .text("zoom_in", "Zoom In")
                .text("zoom_out", "Zoom Out")
                .text("zoom_reset", "Reset Zoom (100%)")
                .build()?;

            let engine_menu = SubmenuBuilder::new(app, "Engine")
                .text("engine_restart", "Restart Local Engine")
                .build()?;

            let menu = MenuBuilder::new(app)
                .items(&[&workspaces_menu, &view_menu, &engine_menu])
                .build()?;
            app.set_menu(menu)?;

            let handle = app.handle().clone();
            let state = app.state::<BackendState>();
            state.start_and_wait(handle);
            Ok(())
        })
        .on_menu_event(|app, event| {
            let state = app.state::<BackendState>();
            let status = state.status();
            let navigate = |subpath: &str| {
                if let Some(win) = app.get_webview_window("main") {
                    if let Ok(url) = Url::parse(&format!("{}{}", status.base_url, subpath)) {
                        let _ = win.navigate(url);
                    }
                }
            };
            match event.id().as_ref() {
                "ws_dashboard" => navigate("/dashboard"),
                "ws_demo" => navigate("/demo"),
                "ws_docs" => navigate("/docs"),
                "view_reload" => {
                    if let Some(win) = app.get_webview_window("main") {
                        let _ = win.eval("window.location.reload()");
                    }
                }
                "zoom_in" => {
                    if let Some(win) = app.get_webview_window("main") {
                        let z = {
                            let mut g = state.inner.lock().unwrap();
                            g.zoom = (g.zoom + 0.1).min(2.0);
                            g.zoom
                        };
                        let _ = win.set_zoom(z);
                    }
                }
                "zoom_out" => {
                    if let Some(win) = app.get_webview_window("main") {
                        let z = {
                            let mut g = state.inner.lock().unwrap();
                            g.zoom = (g.zoom - 0.1).max(0.6);
                            g.zoom
                        };
                        let _ = win.set_zoom(z);
                    }
                }
                "zoom_reset" => {
                    if let Some(win) = app.get_webview_window("main") {
                        {
                            let mut g = state.inner.lock().unwrap();
                            g.zoom = 1.0;
                        }
                        let _ = win.set_zoom(1.0);
                    }
                }
                "engine_restart" => {
                    state.start_and_wait(app.clone());
                }
                "app_quit" => {
                    state.stop();
                    app.exit(0);
                }
                _ => {}
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building Arch Agent Tauri application");

    app.run(move |_app_handle, event| {
        if matches!(event, RunEvent::Exit | RunEvent::ExitRequested { .. }) {
            backend_for_exit.stop();
        }
    });
}
