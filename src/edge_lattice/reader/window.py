"""One full-image push per device per release window.

A release window names a rollout opportunity.  Publishing a revision opens (or
reopens) a window bound to that revision; every device may receive at most one
complete image inside it.  A retry of an accepted push is idempotent, and a
rejected push never consumes the device's allowance.
"""
import fcntl
import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..tiles.service import name


class WindowConflict(ValueError):
    """The device already received a different image in this window."""


def _read(path: Path) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("pushes"), dict):
        raise ValueError("invalid release window record")
    return document


class Windows:
    def __init__(self, root: Path):
        self.home = root / "windows"

    def _file(self, window: str) -> Path:
        return self.home / f"{name(window, 'release window')}.json"

    def _pointer(self) -> Path:
        return self.home / "current"

    def _save(self, path: Path, document: dict) -> None:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.home, delete=False) as temp:
            try:
                json.dump(document, temp, sort_keys=True)
                temp.flush()
                os.fsync(temp.fileno())
                os.replace(temp.name, path)
            finally:
                Path(temp.name).unlink(missing_ok=True)

    @contextmanager
    def lock(self, window: str):
        path = self._file(window)
        self.home.mkdir(parents=True, exist_ok=True)
        with path.with_suffix(".lock").open("a", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            yield path

    def open(self, window: str, revision: str) -> dict:
        name(window, "release window")
        name(revision, "revision")
        with self.lock(window) as path:
            if path.exists():
                document = _read(path)
                if document.get("revision") != revision:
                    raise WindowConflict(
                        f"release window {window} already opened for revision {document.get('revision')}"
                    )
            else:
                document = {"window": window, "revision": revision, "pushes": {}}
                self._save(path, document)
            pointer = self._pointer()
            if not pointer.exists() or pointer.read_text(encoding="utf-8").strip() != window:
                temp = pointer.with_suffix(".new")
                temp.write_text(window, encoding="utf-8")
                os.replace(temp, pointer)
            return dict(document)

    def current(self) -> str | None:
        pointer = self._pointer()
        if not pointer.exists():
            return None
        window = pointer.read_text(encoding="utf-8").strip()
        if not window or not self._file(window).exists():
            return None
        return window

    def show(self, window: str | None = None) -> dict:
        selected = window or self.current()
        if selected is None:
            return {"window": None, "revision": None, "pushes": {}}
        return _read(self._file(selected))

    def charge(self, window: str, device: str, revision: str) -> str:
        """Record a push, returning ``charged`` or ``replay``.

        Raises ``WindowConflict`` when the device's one allowance already went
        to a different revision.
        """
        name(device, "device key")
        name(revision, "revision")
        with self.lock(window) as path:
            if not path.exists():
                raise ValueError(f"unknown release window: {window}")
            document = _read(path)
            previous = document["pushes"].get(device)
            if previous is None:
                document["pushes"][device] = revision
                self._save(path, document)
                return "charged"
            if previous == revision:
                return "replay"
            raise WindowConflict(
                f"release window {window} already pushed {previous} to {device}; "
                f"one full image per device per window ({revision} refused)"
            )

    def refund(self, window: str, device: str, revision: str) -> None:
        """Return an allowance after the device itself refused the image."""
        with self.lock(window) as path:
            if not path.exists():
                return
            document = _read(path)
            if document["pushes"].get(device) == revision:
                del document["pushes"][device]
                self._save(path, document)
