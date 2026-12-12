"""Run the API on the loopback listener supplied by the development launcher."""

import socket
import sys

import uvicorn


def main() -> None:
    with socket.socket(fileno=int(sys.argv[1])) as listener:
        if (
            listener.family != socket.AF_INET
            or listener.getsockname()[0] != "127.0.0.1"
        ):
            raise SystemExit("The local API requires a loopback listener.")
        config = uvicorn.Config("services.api.main:app", access_log=False)
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
