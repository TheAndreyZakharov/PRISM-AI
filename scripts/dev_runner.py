"""Run the development services for the lifetime of the Tauri command."""

import os
import re
import signal
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
VITE_PORT = 1420
HTTP = build_opener(ProxyHandler({}))


def stop_process(process: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def wait_for_http(
    url: str,
    process: subprocess.Popen[bytes],
    marker: bytes,
    *,
    readiness: bool = False,
) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Process exited before {url} became ready.")
        try:
            with HTTP.open(url, timeout=1) as response:
                if response.status == 200 and marker in response.read(8192):
                    return
        except HTTPError as error:
            with error:
                if readiness and error.code == 503:
                    raise RuntimeError(
                        "The local API started but its profile database is unavailable or incompatible."
                    ) from error
        except (URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for {url}.")


def start_desktop() -> int:
    profile = os.environ.get("PRISM_DEV_PROFILE", "dev")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", profile):
        raise RuntimeError("PRISM_DEV_PROFILE must be a simple profile name.")
    profile_root = ROOT / ".local/profiles"
    profile_path = (profile_root / profile).resolve()
    if profile_path.parent != profile_root:
        raise RuntimeError("The development profile must stay inside .local/profiles.")
    profile_path.mkdir(parents=True, exist_ok=True)
    env = os.environ | {"PRISM_PROFILE_DIR": str(profile_path)}

    with socket.socket() as port_check:
        try:
            port_check.bind(("127.0.0.1", VITE_PORT))
        except OSError as error:
            raise RuntimeError(f"Vite port {VITE_PORT} is unavailable.") from error

    database = profile_path / "recruitment.sqlite3"
    if not database.exists():
        config = ROOT / "alembic.ini"
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(config), "upgrade", "head"],
            cwd=ROOT,
            env=env | {"PRISM_MIGRATION_DB": str(database)},
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError("Could not initialize the development database.")

    with ExitStack() as stack:

        def spawn(
            *args: str, pass_fds: tuple[int, ...] = ()
        ) -> subprocess.Popen[bytes]:
            process = subprocess.Popen(
                args, cwd=ROOT, env=env, start_new_session=True, pass_fds=pass_fds
            )
            stack.callback(stop_process, process)
            return process

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            api_url = f"http://127.0.0.1:{port}"
            env["PRISM_API_PORT"] = str(port)
            fd = listener.fileno()
            api = spawn(
                sys.executable, "-m", "services.api.dev", str(fd), pass_fds=(fd,)
            )

        wait_for_http(f"{api_url}/health", api, b'{"status":"ok"}')
        wait_for_http(f"{api_url}/ready", api, b'"status":"ready"', readiness=True)
        print(f"Local API ready at {api_url}/health", flush=True)
        vite = spawn("npm", "run", "dev", "--workspace", "@prism-ai/desktop")
        wait_for_http(
            f"http://127.0.0.1:{VITE_PORT}/", vite, b"<title>PRISM-AI</title>"
        )
        desktop = spawn(
            "npm",
            "run",
            "tauri",
            "--workspace",
            "@prism-ai/desktop",
            "--",
            "dev",
            "--no-watch",
            "--",
            "--locked",
        )
        while desktop.poll() is None:
            if api.poll() is not None or vite.poll() is not None:
                raise RuntimeError("The local API or Vite exited unexpectedly.")
            time.sleep(0.2)
        return desktop.returncode


def interrupt(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    try:
        raise SystemExit(start_desktop())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except (OSError, RuntimeError) as error:
        raise SystemExit(f"PRISM-AI: {error}") from error
