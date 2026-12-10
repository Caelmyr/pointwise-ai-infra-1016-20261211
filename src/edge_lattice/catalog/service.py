"""Read and publish immutable model images by revision."""
import hashlib
import os
import tempfile
from pathlib import Path

from ..tiles.service import name
from .contracts import Bundle, BundleConflict
from .image import deserialize, serialize


class Catalog:
    def __init__(self, home: Path):
        self.home = home / "images"

    def _file(self, revision: str) -> Path:
        return self.home / f"{name(revision, 'revision')}.elat"

    def add(self, image: Bundle) -> dict:
        contents = serialize(image)
        path = self._file(image.revision)
        self.home.mkdir(exist_ok=True, parents=True)
        fd, temporary = tempfile.mkstemp(dir=self.home, prefix=".image-")
        temporary = Path(temporary)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(contents)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary, path)
                directory = os.open(self.home, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            except FileExistsError:
                if contents != path.read_bytes():
                    raise BundleConflict(f"different payload previously published as {image.revision}")
        finally:
            temporary.unlink(missing_ok=True)
        return {**image.metadata(), "sha256": hashlib.sha256(contents).hexdigest()}

    def load(self, revision: str) -> Bundle:
        image = deserialize(self._file(revision).read_bytes())
        if image.revision != revision:
            raise ValueError("image revision does not match filename")
        return image

    def revisions(self) -> list[str]:
        return sorted(path.stem for path in self.home.glob("*.elat"))

    def index(self) -> list[dict]:
        images = []
        for revision in self.revisions():
            image = self.load(revision)
            images.append({"revision": revision, "base": image.source, "required_bits": list(image.required_widths),
                           "size": len(image.payload), "fine_tiles": image.certificate.get("fine_tiles", [])})
        return images

    def audit(self, revision: str) -> dict:
        from ..codec.service import digest_table, payload_shape

        image = self.load(revision)
        return {"revision": image.revision, "source": image.source, "limit": image.limit,
                "bytes": len(image.payload), "tables": digest_table(image.descriptors, image.payload),
                "layout": payload_shape(image.descriptors, image.payload)}

    def import_file(self, source: Path) -> dict:
        payload = source.read_bytes()
        image = deserialize(payload)
        return self.add(image)

    def export_file(self, revision: str, target: Path) -> dict:
        image = self.load(revision)
        contents = serialize(image)
        try:
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
        except FileExistsError as exc:
            raise BundleConflict(f"export path already exists: {target.name}") from exc
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(contents)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return {"revision": revision, "bytes": len(contents), "sha256": hashlib.sha256(contents).hexdigest()}

    def verify_against(self, revision: str, expected_hash: str) -> dict:
        artifact = self.load(revision)
        actual = hashlib.sha256(serialize(artifact)).hexdigest()
        if actual != expected_hash:
            raise ValueError("manifest digest differs from release receipt")
        return {"revision": revision, "sha256": actual, "payload_bytes": len(artifact.payload)}
