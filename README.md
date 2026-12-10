# Edge Lattice

## Run locally

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -v
pytest -q
STATE=$(mktemp -d)
python3 -m edge_lattice --state "$STATE" demo
python3 -m edge_lattice bench --cells 281 --trials 5
python3 -m edge_lattice fuzz --rounds 31
```

## Build a checkpoint and install it on a reader

Use a new `--state` directory for the following commands. `report` inspects source layouts, cell support and uncovered gaps. `replay` takes alternative slice lengths, like `1 3 8`. `options` describes supported bundle encodings, eligible readers and the default plan. Checkpoint creation and device installation are separate operations.

`publish` is the operator entry point: it applies the default width policy (fine-capable when it fits the budget, otherwise the most broadly readable image) and reports per-firmware lanes and device eligibility. `pack ... [--wide TILE]` stays available for offline trials. `deploy` pushes one full image per device per release window; retries are idempotent. `query` shows which lanes the installed image serves on a device.

```sh
STATE=$(mktemp -d)
python3 -m edge_lattice --state "$STATE" seed examples/blueprint.json examples/seed.json
python3 -m edge_lattice --state "$STATE" options examples/blueprint.json examples/fragments.jsonl
python3 -m edge_lattice --state "$STATE" register kiosk-v1 v1
python3 -m edge_lattice --state "$STATE" register kiosk-v2 v2
python3 -m edge_lattice --state "$STATE" install kiosk-v1 anchor
python3 -m edge_lattice --state "$STATE" install kiosk-v2 anchor
python3 -m edge_lattice --state "$STATE" publish examples/blueprint.json examples/fragments.jsonl field
python3 -m edge_lattice --state "$STATE" deploy 2026-12 field kiosk-v1 kiosk-v2
python3 -m edge_lattice --state "$STATE" query kiosk-v1        # stays on anchor, ordinary lane
python3 -m edge_lattice --state "$STATE" lookup kiosk-v2 detail --lane fine
python3 -m edge_lattice --state "$STATE" pack examples/blueprint.json examples/fragments.jsonl mixed --wide detail
python3 -m edge_lattice --state "$STATE" install kiosk-v1 mixed   # refused: v1 cannot decode 8-bit tiles
python3 -m edge_lattice --state "$STATE" deploy 2026-12b mixed kiosk-v1 kiosk-v2
python3 -m edge_lattice --state "$STATE" release
```

`audit field` reports byte ranges, widths and scales from the verified file. `serve` provides a local API with `/routes` and the operations in `docs/SPEC.md`.

## Optional container

```sh
docker compose up --build
curl http://localhost:21276/healthz
docker compose down
```
