use serde_json::Value;
use std::{
    io::{BufRead, BufReader},
    net::TcpListener,
    path::Path,
    process::{Child, Command, Stdio},
    sync::Mutex,
    time::{Duration, Instant},
};
use tauri::Manager;
use uuid::Uuid;

struct Backend {
    child: Child,
    port: u16,
}

impl Backend {
    fn shutdown(&mut self) {
        // Closing stdin asks the Python supervisor to stop uvicorn gracefully.
        drop(self.child.stdin.take());
        let deadline = Instant::now() + Duration::from_secs(5);
        loop {
            match self.child.try_wait() {
                Ok(Some(_)) => return,
                Ok(None) if Instant::now() < deadline => {
                    std::thread::sleep(Duration::from_millis(50));
                }
                _ => break,
            }
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Drop for Backend {
    fn drop(&mut self) {
        self.shutdown();
    }
}

struct BackendState(Mutex<Option<Backend>>);

fn launch_token() -> String {
    format!("{}{}", Uuid::new_v4().simple(), Uuid::new_v4().simple())
}

fn select_port(preferred: u16) -> Result<u16, String> {
    match TcpListener::bind(("127.0.0.1", preferred)) {
        Ok(listener) => listener
            .local_addr()
            .map(|address| address.port())
            .map_err(|error| error.to_string()),
        Err(error) if error.kind() == std::io::ErrorKind::AddrInUse => {
            let listener = TcpListener::bind(("127.0.0.1", 0)).map_err(|fallback| {
                format!("固定端口 {preferred} 已被占用，且无法选择临时端口：{fallback}")
            })?;
            let port = listener
                .local_addr()
                .map_err(|error| error.to_string())?
                .port();
            eprintln!("[host] 端口 {preferred} 已被占用，Python 服务改用临时端口 {port}");
            Ok(port)
        }
        Err(error) => Err(format!("无法绑定端口 {preferred}：{error}")),
    }
}

fn start_backend(app_data: &Path, api_token: &str, preferred_port: u16) -> Result<Backend, String> {
    let port = select_port(preferred_port)?;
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
        .arg(port.to_string())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .map_err(|e| format!("Python 启动失败，请先 uv sync：{e}"))?;

    let stdout = child.stdout.take().unwrap();
    let token = api_token.to_owned();
    std::thread::spawn(move || {
        let mut lines = BufReader::new(stdout).lines();
        match lines.next() {
            Some(Ok(line)) => match serde_json::from_str::<Value>(&line) {
                Ok(ready) if ready["type"] == "ready" && ready["protocol_version"] == 1 => {}
                Ok(error) if error["type"] == "error" => {
                    let message = error["message"].as_str().unwrap_or("未知错误");
                    eprintln!(
                        "[host] Python 启动失败：{}",
                        message.replace(&token, "[redacted]")
                    );
                }
                _ => eprintln!("[host] Python 启动协议错误，请检查终端日志"),
            },
            _ => eprintln!("[host] Python 启动失败，请检查终端日志"),
        }
        // Keep draining stdout for the lifetime of the child.
        for line in lines {
            if line.is_err() {
                break;
            }
        }
    });
    Ok(Backend { child, port })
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
            let mut backend_port = 8765;
            let backend = if start_python {
                let result = app
                    .path()
                    .app_data_dir()
                    .map_err(|e| e.to_string())
                    .and_then(|path| start_backend(&path, api_token.as_deref().unwrap(), 8765));
                match result {
                    Ok(backend) => {
                        backend_port = backend.port;
                        eprintln!(
                            "[host] Python 服务地址：http://127.0.0.1:{backend_port}，WebSocket：ws://127.0.0.1:{backend_port}/v1/ws"
                        );
                        Some(backend)
                    }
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
                serde_json::to_string(&format!("ws://127.0.0.1:{backend_port}/v1/ws"))?,
                serde_json::to_string(&format!("http://127.0.0.1:{backend_port}"))?,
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
                    backend.shutdown();
                }
            };
        }
    });
}
