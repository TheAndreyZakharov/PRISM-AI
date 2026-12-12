"""Run the development services for the lifetime of the Tauri command."""

import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

from services.api.db.profile import prepare_database, profile_lock
from services.api.storage.activation import PROFILE_NAME, selected_profile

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


def start_desktop(
    profile: str,
    profile_root: Path,
    shell: Path | None = None,
    *,
    cloudflare_env: str | None = None,
) -> int:
    if not PROFILE_NAME.fullmatch(profile):
        raise RuntimeError("PRISM_DEV_PROFILE must be a simple profile name.")
    profile_path = profile_root / profile
    if profile_path.resolve().parent != profile_root:
        raise RuntimeError("The development profile must stay inside .local/profiles.")
    env = os.environ | {"PRISM_PROFILE_DIR": str(profile_path)}
    env.pop("PRISM_API_SESSION", None)

    if shell is None:
        with socket.socket() as port_check:
            try:
                port_check.bind(("127.0.0.1", VITE_PORT))
            except OSError as error:
                raise RuntimeError(f"Vite port {VITE_PORT} is unavailable.") from error

    with profile_lock(profile_path), ExitStack() as stack:
        prepare_database(profile_path, ROOT / "alembic.ini")
        session = {"PRISM_API_SESSION": secrets.token_urlsafe(32)}

        def spawn(
            *args: str,
            pass_fds: tuple[int, ...] = (),
            authenticated: bool = False,
            extra_env: dict[str, str] | None = None,
        ) -> subprocess.Popen[bytes]:
            process = subprocess.Popen(
                args,
                cwd=ROOT,
                env=env | (session if authenticated else {}) | (extra_env or {}),
                start_new_session=True,
                pass_fds=pass_fds,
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
                sys.executable,
                "-m",
                "services.api.dev",
                str(fd),
                pass_fds=(fd,),
                authenticated=True,
            )

        wait_for_http(f"{api_url}/health", api, b'{"status":"ok"}')
        wait_for_http(f"{api_url}/ready", api, b'"status":"ready"', readiness=True)
        print(f"Local API ready at {api_url}/health", flush=True)
        desktop_env = (
            {"PRISM_CLOUDFLARE_ENV_FILE": cloudflare_env} if cloudflare_env else {}
        )
        if shell:
            desktop = spawn(str(shell), authenticated=True, extra_env=desktop_env)
            vite = None
        else:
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
                authenticated=True,
                extra_env=desktop_env,
            )
        while desktop.poll() is None:
            if api.poll() is not None or vite and vite.poll() is not None:
                raise RuntimeError("A local desktop service exited unexpectedly.")
            time.sleep(0.2)
        return desktop.returncode


def run_desktop() -> int:
    home = ROOT / ".local/profiles"
    shell = None
    acceptance = os.environ.get("PRISM_ACCEPTANCE_RUN")
    cloudflare_env = os.environ.pop("PRISM_CLOUDFLARE_ENV_FILE", None)
    if acceptance:
        if not PROFILE_NAME.fullmatch(acceptance):
            raise RuntimeError("PRISM_ACCEPTANCE_RUN must be a simple run ID.")
        home /= f"acceptance-{acceptance}"
        if home.is_symlink():
            raise RuntimeError("The acceptance directory must remain local.")
        release = ROOT / "target/release"
        bundle = release / "bundle/macos/PRISM-AI.app/Contents/MacOS/prism-ai"
        shell = bundle if bundle.is_file() else release / "prism-ai"
        if not shell.is_file():
            raise RuntimeError(
                "Build the production desktop with Tauri --no-bundle first."
            )
    selection = selected_profile(home)
    profile = (
        (None if acceptance else os.environ.get("PRISM_DEV_PROFILE"))
        or selection
        or "dev"
    )
    while True:
        result = start_desktop(profile, home, shell, cloudflare_env=cloudflare_env)
        cloudflare_env = None
        next_profile = selected_profile(home)
        if not next_profile or next_profile == selection or next_profile == profile:
            return result
        selection, profile = next_profile, next_profile


def interrupt(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    try:
        raise SystemExit(run_desktop())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except (OSError, RuntimeError) as error:
        raise SystemExit(f"PRISM-AI: {error}") from error
