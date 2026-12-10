"""Install and read a complete checkpoint on an edge reader."""
from fractions import Fraction
from pathlib import Path

from ..catalog.contracts import Bundle
from ..catalog.service import Catalog
from ..codec.service import decode_tile
from ..tiles.service import name, number
from .ledger import Ledger


class Fleet:
    def __init__(self, root: Path):
        self.catalog = Catalog(root)
        self.ledger = Ledger(root)

    def register(self, key: str, firmware: str) -> dict:
        return self.ledger.register(key, firmware).as_dict()

    @staticmethod
    def _qualifier(image: Bundle):
        def eligible(device) -> None:
            unsupported = set(image.required_widths) - device.bits
            if unsupported:
                raise ValueError(
                    f"firmware {device.firmware} cannot decode widths {sorted(unsupported)}; "
                    f"refusing to install {image.revision} and leaving {device.installed or 'no revision'} in place"
                )
        return eligible

    def activate(self, key: str, revision: str) -> dict:
        image = self.catalog.load(revision)
        return self.ledger.selection(key, revision, self._qualifier(image)).as_dict()

    def installed(self, key: str) -> tuple[Bundle, dict]:
        device = self.ledger.read(key)
        if device.installed is None:
            raise ValueError("device has no installed image")
        image = self.catalog.load(device.installed)
        unsupported = set(image.required_widths) - device.bits
        if unsupported:
            raise ValueError(f"firmware {device.firmware} cannot decode widths {sorted(unsupported)}")
        return image, device.as_dict()

    def _query_tile(self, key: str, tile: str, lane: str):
        image, _ = self.installed(key)
        if tile not in image.descriptors:
            raise ValueError(f"tile does not exist: {tile}")
        record = image.certificate["tiles"].get(tile, {})
        if lane not in ("ordinary", "fine") or not record.get(lane, False):
            raise ValueError(f"tile {tile} is not certified for {lane} lookup")
        return image, decode_tile(image.descriptors[tile], image.payload)

    def lookup(self, key: str, tile: str, lane: str) -> dict:
        image, values = self._query_tile(key, tile, lane)
        return {"device": key, "revision": image.revision, "tile": tile, "lane": lane,
                "values": [str(value) for value in values]}

    def query(self, key: str) -> dict:
        """Which lanes and tiles the currently installed image serves."""
        image, status = self.installed(key)
        ordinary = sorted(name for name, row in image.certificate["tiles"].items() if row["ordinary"])
        fine = sorted(name for name, row in image.certificate["tiles"].items() if row["fine"])
        return {"device": key, "firmware": status["firmware"], "revision": image.revision,
                "widths": list(image.required_widths), "ordinary": {"available": image.certificate["ordinary"],
                                                                   "tiles": ordinary},
                "fine": {"available": bool(fine), "tiles": fine}}

    def score(self, key: str, tile: str, lane: str, query: list) -> dict:
        image, values = self._query_tile(key, tile, lane)
        if not isinstance(query, list) or len(query) != len(values):
            raise ValueError("query vector does not fit tile")
        weights = [number(value, "query feature") for value in query]
        score = sum((a * b for a, b in zip(values, weights)), Fraction(0))
        return {"revision": image.revision, "device": key, "tile": tile, "score": str(score)}

    def utilization(self) -> list[dict]:
        counts = {}
        for device in self.ledger.fleet():
            key = device.firmware, device.installed
            counts[key] = counts.get(key, 0) + 1
        return [{"firmware": firmware, "revision": revision, "count": count}
                for (firmware, revision), count in sorted(counts.items(), key=lambda pair: (pair[0][0], pair[0][1] or ""))]

    def readiness(self, revision: str) -> dict:
        image = self.catalog.load(revision)
        result = []
        for device in self.ledger.fleet():
            missing = sorted(set(image.required_widths) - device.bits)
            result.append({"device": device.key, "installed": device.installed, "missing_widths": missing,
                           "compatible": not missing})
        return {"revision": revision, "devices": result, "required_widths": list(image.required_widths)}

    def shortlist(self, key: str, lane: str) -> dict:
        if lane not in ("ordinary", "fine"):
            raise ValueError("invalid lane")
        image, status = self.installed(key)
        eligible = sorted(key for key, entry in image.certificate["tiles"].items() if entry[lane])
        return {"revision": image.revision, "device": status["device"], "lane": lane, "tiles": eligible}

    def window(self, key: str, tile: str, lane: str, first: int, stop: int) -> dict:
        from ..codec.service import read_window

        image, _ = self.installed(key)
        record = image.certificate["tiles"].get(tile, {})
        if lane not in ("ordinary", "fine") or not record.get(lane, False):
            raise ValueError(f"tile {tile} is not certified for {lane} lookup")
        result = read_window(image.descriptors[tile], image.payload, first, stop)
        return {"device": key, "revision": image.revision, "tile": tile,
                "from": first, "to": stop, "values": [str(value) for value in result]}

    def diagnose(self) -> list[dict]:
        outcome = []
        for device in self.ledger.fleet():
            record = device.as_dict()
            rows = []
            for revision in dict.fromkeys(device.history):
                try:
                    image = self.catalog.load(revision)
                except (ValueError, OSError) as exc:
                    rows.append({"revision": revision, "available": False, "error": str(exc)})
                    continue
                widths = set(image.required_widths) - device.bits
                rows.append({"revision": revision, "available": not widths, "unsupported": sorted(widths)})
            outcome.append({**record, "archive": rows})
        return outcome
