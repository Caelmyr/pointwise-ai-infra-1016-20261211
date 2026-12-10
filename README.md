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

Use a new `--state` directory for the following commands. `report` inspects source layouts and cell support. `replay` takes alternative slice lengths, like `1 3 8`. `options` describes supported bundle encodings and readers. Checkpoint creation and device installation are separate operations.

```sh
STATE=$(mktemp -d)
python3 -m edge_lattice --state "$STATE" seed examples/blueprint.json examples/seed.json
python3 -m edge_lattice --state "$STATE" options examples/blueprint.json examples/fragments.jsonl
python3 -m edge_lattice --state "$STATE" pack examples/blueprint.json examples/fragments.jsonl field
python3 -m edge_lattice --state "$STATE" register kiosk v1
python3 -m edge_lattice --state "$STATE" readiness field
python3 -m edge_lattice --state "$STATE" install kiosk field
python3 -m edge_lattice --state "$STATE" lookup kiosk detail
```

`audit field` reports byte ranges, widths and scales from the verified file. `serve` provides a local API with `/routes` and the operations in `docs/SPEC.md`.

## Optional container

```sh
docker compose up --build
curl http://localhost:21276/healthz
docker compose down
```
