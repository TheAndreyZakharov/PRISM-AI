"""Start the private packaged API and stop it when the owning desktop exits."""

import argparse
import json
import os
import socket
import sys
import tempfile
from multiprocessing import freeze_support
from pathlib import Path
from secrets import token_urlsafe
from threading import Thread

import uvicorn

from services.api.db.profile import prepare_database, profile_lock
from services.api.storage.activation import selected_profile

RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))


def serve(home: Path) -> None:
    if not home.is_absolute() or home.is_symlink():
        raise RuntimeError("The application requires an owned absolute profile root.")
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if home.stat().st_uid != os.getuid():
        raise RuntimeError("The profile root must belong to the current user.")
    home.chmod(0o700)
    profile = home / (selected_profile(home) or "local")
    with profile_lock(profile):
        for directory in (profile / "runtime", profile / "cache"):
            if directory.is_symlink():
                raise RuntimeError("Profile runtime directories must stay local.")
            directory.mkdir(mode=0o700, exist_ok=True)
            directory.chmod(0o700)
        tempfile.tempdir = str(profile / "runtime")
        os.environ["XDG_CACHE_HOME"] = str(profile / "cache")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_HOME"] = str(profile / "cache" / "huggingface")
        os.environ["TORCH_HOME"] = str(profile / "cache" / "torch")
        os.environ["PRISM_TESSDATA_DIR"] = str(RESOURCES / "tessdata")

        from services.api.main import create_app

        database = prepare_database(profile, RESOURCES / "alembic.ini")
        session = token_urlsafe(32)
        app = create_app(database, session)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            config = uvicorn.Config(
                app,
                host="127.0.0.1",
                access_log=False,
                log_level="warning",
                timeout_graceful_shutdown=3,
                loop="asyncio",
                http="h11",
                ws="none",
            )
            server = uvicorn.Server(config)

            def watch_desktop():
                while sys.stdin.buffer.read(4096):
                    pass
                server.should_exit = True

            Thread(target=watch_desktop, daemon=True, name="prism-parent").start()
            print(
                json.dumps(
                    {
                        "port": listener.getsockname()[1],
                        "session": session,
                        "profile": str(profile),
                    }
                ),
                flush=True,
            )
            server.run(sockets=[listener])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile-root", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        serve(arguments.profile_root)
    except (OSError, RuntimeError, ValueError):
        raise SystemExit("PRISM-AI could not open the local profile.") from None


if __name__ == "__main__":
    freeze_support()
    main()
