"""Self-verifying binary container for manifests and tile payloads."""
import hashlib
import hmac
import json
import struct

from ..calibration.service import verify_certificate_layout
from ..codec.service import validate_offsets
from ..tiles.service import name
from .contracts import Bundle, MAGIC, MAX_HEADER


def serialize(bundle: Bundle) -> bytes:
    validate_offsets(bundle.descriptors, len(bundle.payload))
    verify_certificate_layout(bundle.certificate, bundle.descriptors)
    if len(bundle.payload) > bundle.limit or not bundle.descriptors:
        raise ValueError("bundle violates its binary envelope")
    meta = json.dumps(bundle.metadata(), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    if len(meta) > MAX_HEADER:
        raise ValueError("manifest too large")
    image = MAGIC + struct.pack(">I", len(meta)) + meta + bundle.payload
    return image + hashlib.sha256(image).digest()


def deserialize(data: bytes) -> Bundle:
    first = len(MAGIC) + 4
    if not data.startswith(MAGIC) or len(data) < first + 32:
        raise ValueError("unrecognized bundle")
    header, payload_digest = data[:-32], data[-32:]
    if not hmac.compare_digest(hashlib.sha256(header).digest(), payload_digest):
        raise ValueError("edge image checksum mismatch")
    size, = struct.unpack_from(">I", header, len(MAGIC))
    end = first + size
    if size <= 0 or size > MAX_HEADER or end > len(header):
        raise ValueError("invalid manifest byte range")
    try:
        info = json.loads(header[first:end])
        revision = name(info["revision"], "revision")
        source = name(info["source"], "source revision")
        descriptors, certificate = info["tiles"], info["certificate"]
        limit = info["limit"]
    except (KeyError, TypeError, UnicodeError) as exc:
        raise ValueError("invalid bundle manifest") from exc
    remaining = data[end:-32]
    if type(limit) is not int or not 0 < len(remaining) <= limit or info.get("payload_bytes") != len(remaining):
        raise ValueError("payload does not fit manifest")
    if not isinstance(descriptors, dict) or not descriptors or not isinstance(certificate, dict):
        raise ValueError("manifest is missing its tiles or certificate")
    validate_offsets(descriptors, len(remaining))
    verify_certificate_layout(certificate, descriptors)
    return Bundle(revision, source, descriptors, certificate, remaining, limit)
