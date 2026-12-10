"""Per-device journal with serial state changes and atomic replacement."""
import fcntl
import json
import os
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..tiles.service import name
from .contracts import CAPABILITIES, Device


class Ledger:
    def __init__(self, directory: Path):
        self.directory = directory / "devices"

    def path(self, key: str) -> Path:
        return self.directory / f"{name(key, 'device key')}.json"

    @contextmanager
    def lock(self, key: str):
        file = self.path(key)
        self.directory.mkdir(parents=True, exist_ok=True)
        with file.with_suffix(".lock").open("a", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            yield file

    def read(self, key: str) -> Device:
        document = json.loads(self.path(key).read_text(encoding="utf-8"))
        history = tuple(name(revision, "installed revision") for revision in document["history"])
        if document["device"] != key or document["firmware"] not in CAPABILITIES:
            raise ValueError("invalid device record")
        return Device(key, document["firmware"], history)

    def save(self, path: Path, state: Device) -> Device:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory, delete=False) as temp:
            filename = Path(temp.name)
            try:
                json.dump(state.as_dict(), temp, sort_keys=True)
                temp.flush()
                os.fsync(temp.fileno())
                os.replace(filename, path)
            finally:
                filename.unlink(missing_ok=True)
        return state

    def register(self, key: str, firmware: str) -> Device:
        if firmware not in CAPABILITIES:
            raise ValueError("unsupported firmware")
        with self.lock(key) as path:
            if not path.exists():
                return self.save(path, Device(key, firmware, ()))
            expected = self.read(key)
            if expected.firmware != firmware:
                raise ValueError("device already registered with another firmware")
            return expected

    def selection(self, key: str, revision: str, eligible=None) -> Device:
        """Point a device at a revision after ``eligible(Device)`` approves it.

        The check runs under the device lock, so a concurrent firmware change
        cannot slip between qualification and activation.  Rejected revisions
        leave the journal untouched.
        """
        with self.lock(key) as path:
            current = self.read(key)
            if current.installed == revision:
                return current
            if eligible is not None:
                eligible(current)
            return self.save(path, replace(current, history=(*current.history, revision)))

    def fleet(self) -> tuple[Device, ...]:
        return tuple(self.read(item.stem) for item in sorted(self.directory.glob("*.json")))
