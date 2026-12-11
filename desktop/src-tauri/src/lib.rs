use serde_json::Value;
use std::{
    io::{BufRead, BufReader},
    path::Path,
    process::{Child, Command, Stdio},
    sync::{Mutex, mpsc},
    time::{Duration, Instant},
};
use tauri::Manager;
use uuid::Uuid;

struct Backend {
    child: Child,
}

struct BackendState(Mutex<Option<Backend>>);

fn launch_token() -> String {
    format!("{}{}", Uuid::new_v4().simple(), Uuid::new_v4().simple())
}

fn start_backend(app_data: &Path, api_token: &str) -> Result<Backend, String> {
    std::fs::create_dir_all(app_data).map_err(|e| e.to_string())?;
    let root = Path::new(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .parent()
        .unwrap();
    let python = if cfg!(windows) {
        root.join(".venv/Scripts/python.exe")
    } else {
        root.join(".venv/bin/python")
    };
    let mut child = Command::new(python)
        .current_dir(root)
        .env("GINUS_API_TOKEN", api_token)
        .arg("-m")
        .arg("ginus")
        .arg("--app-data")
        .arg(app_data)
        .arg("--host")
        .arg("127.0.0.1")
        .arg("--port")
        .arg("8765")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .map_err(|e| format!("Python 启动失败，请先 uv sync：{e}"))?;

    let result = (|| -> Result<(), String> {
        let stdout = child.stdout.take().unwrap();
        let (tx, rx) = mpsc::channel();
        std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines() {
                let _ = tx.send(line);
            }
        });
        let line = rx
            .recv_timeout(Duration::from_secs(30))
            .map_err(|e| format!("等待 Python ready 失败：{e}，请检查终端日志"))?
            .map_err(|e| e.to_string())?;
        let ready: Value = serde_json::from_str(&line).map_err(|e| e.to_string())?;
        if ready["type"] != "ready" || ready["protocol_version"] != 1 {
            return Err(format!("Python 启动协议错误：{ready}"));
        }
        Ok(())
    })();
    match result {
        Ok(()) => Ok(Backend { child }),
        Err(error) => {
            let _ = child.kill();
            let _ = child.wait();
            Err(error)
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let start_python = !std::env::args().any(|arg| arg == "--no-backend");
            let api_token = if start_python {
                Some(launch_token())
            } else {
                std::env::var("GINUS_API_TOKEN").ok().filter(|token| !token.is_empty())
            };
            let backend = if start_python {
                let result = app
                    .path()
                    .app_data_dir()
                    .map_err(|e| e.to_string())
                    .and_then(|path| start_backend(&path, api_token.as_deref().unwrap()));
                match result {
                    Ok(backend) => Some(backend),
                    Err(error) => {
                        eprintln!("[host] {error}");
                        None
                    }
                }
            } else {
                eprintln!("[host] Python 服务启动已跳过（--no-backend）");
                None
            };
            app.manage(BackendState(Mutex::new(backend)));
            let bootstrap = format!(
                "if (window.top === window && (window.location.href.startsWith('tauri://localhost/') || window.location.origin === 'http://tauri.localhost' || window.location.origin === 'https://tauri.localhost' || ({} && window.location.origin === 'http://127.0.0.1:1420'))) {{ window.__GINUS_API_TOKEN__ = {}; window.__GINUS_WS__ = {}; window.__GINUS_HTTP__ = {}; }}",
                cfg!(debug_assertions),
                serde_json::to_string(&api_token)?,
                serde_json::to_string("ws://127.0.0.1:8765/v1/ws")?,
                serde_json::to_string("http://127.0.0.1:8765")?,
            );
            let window_config = app.config().app.windows.first().ok_or("Missing window configuration")?;
            tauri::WebviewWindowBuilder::from_config(app, window_config)?
                .initialization_script(bootstrap)
                .build()?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("Tauri 初始化失败");
    app.run(|handle, event| {
        if let tauri::RunEvent::Exit = event {
            let state = handle.state::<BackendState>();
            if let Ok(mut guard) = state.0.lock() {
                if let Some(backend) = guard.as_mut() {
                    // EOF 通知 Python 退出，超时后回收当前应用拥有的进程。
                    drop(backend.child.stdin.take());
                    let deadline = Instant::now() + Duration::from_secs(5);
                    loop {
                        match backend.child.try_wait() {
                            Ok(Some(_)) => break,
                            Ok(None) if Instant::now() < deadline => {
                                std::thread::sleep(Duration::from_millis(50));
                            }
                            _ => {
                                let _ = backend.child.kill();
                                let _ = backend.child.wait();
                                break;
                            }
                        }
                    }
                }
            };
        }
    });
}
