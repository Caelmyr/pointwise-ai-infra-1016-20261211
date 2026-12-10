"""Prepare and install edge embedding tile bundles."""
import argparse
import json
from pathlib import Path
import sys

from .publication.commission import Commission
from .socket_api import listen
from .tiles.service import blueprint, fragments
from .workload import bench, build, fuzz


def main(argv=None):
    ui = argparse.ArgumentParser(description=__doc__)
    ui.add_argument("--state", type=Path, default=Path("edge-state"))
    choices = ui.add_subparsers(dest="action", required=True)
    for action in ("pack", "report", "options"):
        task = choices.add_parser(action)
        task.add_argument("blueprint", type=Path)
        task.add_argument("observations", type=Path)
        if action == "pack":
            task.add_argument("target")
            task.add_argument("--wide", action="append", default=[])
    start = choices.add_parser("seed")
    start.add_argument("blueprint", type=Path)
    start.add_argument("values", type=Path)
    publish = choices.add_parser("publish")
    publish.add_argument("blueprint", type=Path)
    publish.add_argument("observations", type=Path)
    publish.add_argument("revision")
    deploy = choices.add_parser("deploy")
    deploy.add_argument("window")
    deploy.add_argument("revision")
    deploy.add_argument("devices", nargs="+")
    registration = choices.add_parser("register")
    registration.add_argument("device")
    registration.add_argument("firmware")
    install = choices.add_parser("install")
    install.add_argument("device")
    install.add_argument("revision")
    for action in ("lookup", "score"):
        query = choices.add_parser(action)
        query.add_argument("device")
        query.add_argument("tile")
        query.add_argument("--lane", choices=("ordinary", "fine"), default="ordinary")
        if action == "score":
            query.add_argument("features", nargs="+")
    for action in ("images", "fleet", "demo", "diagnose", "release"):
        choices.add_parser(action)
    choices.add_parser("query").add_argument("device")
    transfer = choices.add_parser("transfer")
    move = transfer.add_mutually_exclusive_group(required=True)
    move.add_argument("--export", dest="revision")
    move.add_argument("--import", dest="receive", action="store_true")
    transfer.add_argument("file", type=Path)
    diff = choices.add_parser("compare")
    diff.add_argument("blueprint", type=Path)
    diff.add_argument("previous")
    diff.add_argument("current")
    for action in ("audit", "readiness"):
        choices.add_parser(action).add_argument("revision")
    short = choices.add_parser("shortlist")
    short.add_argument("device")
    short.add_argument("--lane", default="ordinary")
    replay_cuts = choices.add_parser("replay")
    replay_cuts.add_argument("blueprint", type=Path)
    replay_cuts.add_argument("observations", type=Path)
    replay_cuts.add_argument("widths", nargs="+", type=int)
    tune = choices.add_parser("bench")
    tune.add_argument("--cells", type=int, default=281)
    tune.add_argument("--trials", type=int, default=5)
    replay = choices.add_parser("fuzz")
    replay.add_argument("--rounds", type=int, default=31)
    replay.add_argument("--seed", type=int, default=127)
    http = choices.add_parser("serve")
    http.add_argument("--bind", default="127.0.0.1")
    http.add_argument("--port", type=int, default=8080)
    args = ui.parse_args(argv)
    try:
        payload = execute(Commission(args.state), args)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    if payload is not None:
        print(json.dumps(payload, sort_keys=True, ensure_ascii=False))
    return 0


def demo(tool):
    spec, records = build(7, 3, 2)
    tool.seed(spec, {shape.key: [0] * shape.length for shape in spec.shapes})
    tool.pack(spec, "canary", records, [])
    tool.devices.register("kiosk", "v1")
    tool.devices.activate("kiosk", "canary")
    return {"model": tool.devices.lookup("kiosk", "block-0", "ordinary"), "images": tool.catalog.index()}


def execute(tool, args):
    match args.action:
        case "pack":
            return tool.pack(blueprint(args.blueprint), args.target, fragments(args.observations), args.wide)
        case "report" | "options":
            operation = tool.report if args.action == "report" else tool.options
            return operation(blueprint(args.blueprint), fragments(args.observations))
        case "seed":
            return tool.seed(blueprint(args.blueprint), json.loads(args.values.read_text(encoding="utf-8")))
        case "publish":
            return tool.release(blueprint(args.blueprint), args.revision, fragments(args.observations))
        case "deploy":
            return tool.deploy(args.window, args.revision, args.devices)
        case "release":
            return tool.releases.show()
        case "register":
            return tool.devices.register(args.device, args.firmware)
        case "install":
            return tool.devices.activate(args.device, args.revision)
        case "lookup":
            return tool.devices.lookup(args.device, args.tile, args.lane)
        case "query":
            return tool.devices.query(args.device)
        case "score":
            return tool.devices.score(args.device, args.tile, args.lane, args.features)
        case "images":
            return tool.catalog.index()
        case "diagnose":
            return tool.devices.diagnose()
        case "transfer":
            if args.receive:
                return tool.catalog.import_file(args.file)
            return tool.catalog.export_file(args.revision, args.file)
        case "fleet":
            return tool.devices.utilization()
        case "compare":
            return tool.difference(blueprint(args.blueprint), args.previous, args.current)
        case "demo":
            return demo(tool)
        case "bench":
            return bench(args.cells, args.trials)
        case "fuzz":
            return fuzz(args.rounds, args.seed)
        case "audit":
            return tool.catalog.audit(args.revision)
        case "readiness":
            return tool.devices.readiness(args.revision)
        case "shortlist":
            return tool.devices.shortlist(args.device, args.lane)
        case "replay":
            return tool.replay(blueprint(args.blueprint), fragments(args.observations), args.widths)
        case "serve":
            return listen(tool, args.bind, args.port)


if __name__ == "__main__":
    raise SystemExit(main())
