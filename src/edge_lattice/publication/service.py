"""Bridge release operations to a structured request and response surface."""
from ..catalog.contracts import BundleConflict
from ..reader.window import WindowConflict
from ..tiles.service import parse_blueprint, parse_fragment
from .commission import Commission
from .contracts import GET_ROUTES, POST_ROUTES


def dispatch(commission: Commission, verb: str, url: str, raw) -> tuple[int, dict]:
    if verb == "GET":
        match url:
            case "/healthz":
                return 200, {"ok": True}
            case "/routes":
                return 200, {"GET": list(GET_ROUTES), "POST": list(POST_ROUTES)}
            case "/images":
                return 200, {"images": commission.catalog.index()}
            case "/diagnose":
                return 200, {"devices": commission.devices.diagnose()}
            case "/fleet":
                return 200, {"fleet": commission.devices.utilization()}
            case "/release":
                return 200, {"release": commission.releases.show()}
        return 404, {"error": "unknown operator route"}
    if verb != "POST" or url not in POST_ROUTES:
        return 404, {"error": "unknown operator route"}
    if not isinstance(raw, dict):
        return 400, {"error": "request must be an object"}
    endpoints = commission.devices
    try:
        match url:
            case "/register":
                return 201, endpoints.register(raw["device"], raw["firmware"])
            case "/install":
                return 200, endpoints.activate(raw["device"], raw["revision"])
            case "/lookup":
                return 200, endpoints.lookup(raw["device"], raw["tile"], raw.get("lane", "ordinary"))
            case "/query":
                return 200, endpoints.query(raw["device"])
            case "/score":
                return 200, endpoints.score(raw["device"], raw["tile"], raw.get("lane", "ordinary"), raw["query"])
            case "/audit":
                return 200, commission.catalog.audit(raw["revision"])
            case "/readiness":
                return 200, endpoints.readiness(raw["revision"])
            case "/window":
                return 200, endpoints.window(raw["device"], raw["tile"], raw.get("lane", "ordinary"),
                                               raw["first"], raw["stop"])
            case "/verify":
                return 200, commission.catalog.verify_against(raw["revision"], raw["sha256"])
            case "/shortlist":
                return 200, endpoints.shortlist(raw["device"], raw.get("lane", "ordinary"))
            case "/deploy":
                return 200, commission.deploy(raw["window"], raw["revision"], raw["devices"])
        spec = parse_blueprint(raw["blueprint"])
        blocks = tuple(parse_fragment(record) for record in raw["fragments"])
        if url == "/report":
            return 200, commission.report(spec, blocks)
        if url == "/replay":
            return 200, commission.replay(spec, blocks, raw["widths"])
        if url == "/quality":
            return 200, commission.quality(spec, blocks, raw["revision"], raw.get("query"))
        if url == "/options":
            return 200, commission.options(spec, blocks)
        if url == "/publish":
            return 201, commission.release(spec, raw["revision"], blocks)
        return 201, commission.pack(spec, raw["revision"], blocks, raw.get("wide", []))
    except (BundleConflict, WindowConflict) as exc:
        return 409, {"error": str(exc)}
    except FileNotFoundError:
        return 404, {"error": "requested image or device does not exist"}
    except (TypeError, ValueError, KeyError) as exc:
        return 400, {"error": str(exc)}
