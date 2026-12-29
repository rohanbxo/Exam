"""Runs Inkling's server inside the desktop app."""

import json
import logging
import socket
import threading
import urllib.request
from http.client import HTTPException

# Only this computer can reach it, unlike HOST in .env.
HOST = "127.0.0.1"

STATUS_MESSAGE = "Inkling RAG API is running"

# How long closing the app waits for a reply that is still being sent.
FINISH_SECONDS = 5

logger = logging.getLogger("inkling")


class StartError(Exception):
    """A reason Inkling can't start, in words for the person using it."""


def is_taken(port: int) -> bool:
    try:
        socket.create_connection((HOST, port), timeout=1).close()
        return True
    except OSError:
        return False


def fetch(address: str) -> bytes:
    """What a server on this computer answers, or nothing if it doesn't."""
    # Without the empty handler, a proxy set up on this computer would be asked instead.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(address, timeout=5) as reply:
            return reply.read()
    except (OSError, HTTPException):
        return b""


def is_inkling(port: int) -> bool:
    try:
        return json.loads(fetch(f"http://{HOST}:{port}/status")).get("message") == STATUS_MESSAGE
    except (ValueError, AttributeError):
        return False


class Server:
    def __init__(self) -> None:
        self._server = None
        self._thread = None

    def start(self) -> str:
        """Start Inkling and return its address. Takes a while, because the models load."""
        settings = _read_settings()
        port = settings.port
        address = f"http://{HOST}:{port}"
        if is_taken(port):
            # Started from a terminal. Two servers would damage each other's search index.
            if is_inkling(port):
                logger.info("Using the server that is already running on port %d", port)
                return address
            raise StartError(
                f"Another program is using port {port}. Close it, or add a line such as "
                f"PORT={port + 1} to the file called .env in Inkling's folder."
            )

        import uvicorn

        from app.main import app

        self._server = uvicorn.Server(
            uvicorn.Config(
                app, host=HOST, port=port, timeout_graceful_shutdown=FINISH_SECONDS
            )
        )
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        while not self._server.started:
            self._thread.join(0.1)
            if not self._thread.is_alive():
                raise StartError("The server stopped while it was starting.")
        return address

    def stop(self) -> None:
        if self._server and self._thread:
            self._server.should_exit = True
            self._thread.join(FINISH_SECONDS + 5)


def _read_settings():
    from pydantic import ValidationError

    try:
        from app.config import settings
    except ValidationError as error:
        names = [str(part).upper() for problem in error.errors() for part in problem["loc"]]
        if names:
            raise StartError(f"Check these lines in the file called .env: {', '.join(names)}.")
        key = ""
    else:
        key = settings.groq_api_key
        if settings.local_model_url:
            return settings
    if key in ("", "your_groq_api_key_here"):
        raise StartError(
            "Inkling needs your Groq key. Open the file called .env in Inkling's folder with "
            "Notepad, put the key after GROQ_API_KEY=, save it, and open Inkling again. To use your own "
            "model instead, put its address after LOCAL_MODEL_URL=."
        )
    return settings
