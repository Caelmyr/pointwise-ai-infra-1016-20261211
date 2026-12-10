# Edge Lattice design

Replica workers emit signed fixed-point tile fragments. The release tool builds a complete model artifact. Device ledgers track installations independently from the artifact store.

| Subsystem | Responsibility |
|---|---|
| `tiles` | Manifest shape, shift and fragment range validation |
| `merge` | Logical cell support, overlap adjudication and exact weighted reduction |
| `codec` | Canonical nibble and byte encodings, signed payloads and exact readback |
| `calibration` | Compare decoded bytes to trained targets and certify query lanes |
| `catalog` | Publish immutable self-checking image files and validate range metadata |
| `reader` | Persist independent firmware identities and installed revisions |
| `publication` | Connect the training estimate to a local image and operator entry points |

The image file contains a binary version marker, fixed-size header length, JSON manifest, payload and SHA-256 checksum. The catalog publishes an image by linking a fully written temporary file to its immutable revision filename. The device ledger uses an advisory exclusive lock per device and an atomic rename for its state. The firmware is verified when lookup opens the complete installed checkpoint, and again while holding the device lock at installation, so an incompatible image is refused before the journal changes. A diagnostic readiness scan forecasts incompatibilities before manual installation. Workers currently receive their base routing outside the process. The operator can inspect fragment origin in `report`.

A release window is a rollout opportunity bound to one revision. Each device may receive one complete image per window; replaying the same revision is idempotent and a rejected install refunds the allowance, so refusal never costs a device its slot. Default publication prefers a fine-certified encoding when it fits the budget, then broader readability, then fewer bytes; readers that cannot decode the chosen image are deliberately left on their previous revision instead of forcing a fleet-wide downgrade.

The reducer emits exact rational values so support and shifting are combined before rounding for the target lattice. Low-tail padding is rejected on read, and fragment padding contributes no evidence. Artifacts record decoded error per tile. For ordinary lookup, the recorded max cell error must meet the declared tolerance. A high-resolution lookup also needs the tile’s fine capability and exact cell equality.
