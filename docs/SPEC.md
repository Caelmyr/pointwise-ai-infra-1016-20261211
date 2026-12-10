# Edge Lattice contracts

## Training data

The blueprint JSON names the base `revision`, `payload_budget` in bytes excluding transport metadata, and all `tiles`. Each tile has `key`, `length`, `tolerance` and optional `fine`. Base values in a bootstrap file must provide every tile. A worker row gives `source`, `base`, `tile`, absolute `offset`, small signed `shift`, positive integer `support`, and fixed-point `codes`. A code denotes `code × 2^shift`; `null` represents padding. The same source and cell may be resent with the same covered value and support. Conflicting resends fail together. Different sources independently contribute support to that cell.

The codec uses a positive integer unit large enough for the largest absolute coordinate. The symmetric signed widths have maximum codes 7 and 127. Each code is rounded to the closest integer, with ties going to the even code. The low nibble comes first. Odd-sized tiles leave the high nibble empty. The most negative code of each width is reserved.

## Service access

`GET /healthz`, `/routes`, `/images`, `/fleet` return service, route, image and fleet inventories. `/report`, `/options`, `/pack`, `/quality`, `/replay` are POST endpoints that accept `blueprint` and `fragments`; `pack` also takes the target `revision` and optional `wide` tile names. `replay` takes `widths`. `quality` takes `revision` and optional `{tile, features}` under `query`. `/audit`, `/readiness`, `/verify` take the revision and, for verification, the receipt `sha256`.

`POST /register` takes `device` and `firmware`. `POST /install` takes `device` and `revision`. `POST /lookup`, `/window` and `/score` take `device`, `tile` and optional `lane` of `ordinary` or `fine`. `score` additionally takes `query`. `window` accepts inclusive `first` and exclusive `stop` coordinate indices. `shortlist` shows eligible tiles for a device and lane. Every failure returns a structured message and HTTP status.
