use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::{Mutex, OnceLock, mpsc};
use std::thread;
use std::time::{Duration, Instant};
use tauri::Manager;

struct Session {
    port: u16,
    token: String,
    profile: String,
}

struct Service {
    child: Child,
    input: Option<ChildStdin>,
}

static SESSION: OnceLock<Session> = OnceLock::new();
static CHILD: Mutex<Option<Service>> = Mutex::new(None);

pub fn port() -> Result<u16, &'static str> {
    if let Some(session) = SESSION.get() {
        return Ok(session.port);
    }
    std::env::var("PRISM_API_PORT")
        .ok()
        .and_then(|value| value.parse::<u16>().ok())
        .filter(|value| *value != 0)
        .ok_or("api_port_unavailable")
}

pub fn token() -> Result<String, &'static str> {
    if let Some(session) = SESSION.get() {
        return Ok(session.token.clone());
    }
    std::env::var("PRISM_API_SESSION").map_err(|_| "api_session_unavailable")
}

pub fn profile() -> Result<String, &'static str> {
    if let Some(session) = SESSION.get() {
        return Ok(session.profile.clone());
    }
    std::env::var("PRISM_PROFILE_DIR").map_err(|_| "integration_profile_unavailable")
}

pub fn owns_service() -> bool {
    SESSION.get().is_some()
}

fn profile_override() -> Result<Option<PathBuf>, &'static str> {
    let mut arguments = std::env::args_os();
    while let Some(argument) = arguments.next() {
        if argument != "--acceptance-profile-root" {
            continue;
        }
        let root = arguments
            .next()
            .map(PathBuf::from)
            .ok_or("invalid_acceptance_profile")?;
        let valid = root.is_absolute()
            && root
                .file_name()
                .is_some_and(|name| name.to_string_lossy().starts_with("acceptance-"))
            && root
                .parent()
                .is_some_and(|path| path.ends_with(".local/profiles"))
            && !root.is_symlink();
        return valid
            .then_some(Some(root))
            .ok_or("invalid_acceptance_profile");
    }
    Ok(None)
}

fn start(executable: &Path, profile_root: &Path) -> Result<(Service, Session), &'static str> {
    let mut child = Command::new(executable)
        .arg("--profile-root")
        .arg(profile_root)
        .env_remove("PRISM_PROFILE_DIR")
        .env_remove("PRISM_API_PORT")
        .env_remove("PRISM_API_SESSION")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "api_spawn_failed")?;
    let input = child.stdin.take();
    let output = child.stdout.take().ok_or("api_bootstrap_failed")?;
    let (sender, receiver) = mpsc::sync_channel(1);
    thread::spawn(move || {
        let mut line = String::new();
        if BufReader::new(output)
            .take(4096)
            .read_line(&mut line)
            .is_ok()
        {
            let _ = sender.send(line);
        }
    });
    let mut service = Service { child, input };
    let result = (|| {
        let line = receiver
            // A first launch can require macOS to validate the bundled native libraries.
            .recv_timeout(Duration::from_secs(120))
            .map_err(|_| "api_bootstrap_failed")?;
        let payload: serde_json::Value =
            serde_json::from_str(&line).map_err(|_| "api_bootstrap_failed")?;
        let port = payload["port"]
            .as_u64()
            .and_then(|value| u16::try_from(value).ok())
            .filter(|value| *value > 0)
            .ok_or("api_bootstrap_failed")?;
        let token = payload["session"]
            .as_str()
            .filter(|value| value.len() >= 32)
            .ok_or("api_bootstrap_failed")?;
        let profile = payload["profile"]
            .as_str()
            .filter(|value| Path::new(value).parent() == Some(profile_root))
            .ok_or("api_bootstrap_failed")?;
        Ok(Session {
            port,
            token: token.to_owned(),
            profile: profile.to_owned(),
        })
    })();
    match result {
        Ok(session) => Ok((service, session)),
        Err(error) => {
            service.stop();
            Err(error)
        }
    }
}

impl Service {
    fn stop(&mut self) {
        self.input.take();
        let deadline = Instant::now() + Duration::from_secs(6);
        while Instant::now() < deadline {
            match self.child.try_wait() {
                Ok(Some(_)) => return,
                Ok(None) => thread::sleep(Duration::from_millis(60)),
                Err(_) => break,
            }
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

pub fn prepare(app: &tauri::App) -> Result<(), &'static str> {
    let directory = match packaged_resources() {
        Some(directory) => directory,
        None => app
            .path()
            .resource_dir()
            .map_err(|_| "resources_unavailable")?,
    };
    let executable = directory.join("runtime/prism-api");
    if !executable.is_file() {
        return Ok(());
    }
    let profile_root = match profile_override()? {
        Some(root) => root,
        None => app
            .path()
            .app_data_dir()
            .map_err(|_| "profile_root_unavailable")?
            .join("profiles"),
    };
    let (mut service, session) = start(&executable, &profile_root)?;
    SESSION.set(session).map_err(|_| {
        service.stop();
        "api_bootstrap_failed"
    })?;
    *CHILD.lock().map_err(|_| "api_bootstrap_failed")? = Some(service);
    Ok(())
}

fn packaged_resources() -> Option<PathBuf> {
    let executable = std::env::current_exe().ok()?.canonicalize().ok()?;
    let binaries = executable.parent()?;
    let contents = binaries.parent()?;
    let bundle = contents.parent()?;
    if binaries.file_name()? != "MacOS"
        || contents.file_name()? != "Contents"
        || bundle.extension()? != "app"
    {
        return None;
    }
    Some(contents.join("Resources"))
}

pub fn stop() {
    if let Ok(mut child) = CHILD.lock()
        && let Some(mut service) = child.take()
    {
        service.stop();
    }
}
