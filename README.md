# Bottleneck Radar × SumCode + Escalation Dampening Engine

Watches flow across a work graph (SumCode projects / bead-bus) and flags where
work silently stalls or dies; the Escalation Dampening Engine (EDE) decides
who gets woken, how loud, on what clock, and when to shut up.

**Status: PROPOSED — published at github.com/BrandonDucar/bottleneck-radar.**
SPEC V1 (`docs/SPEC-V1.md`) is a proposed spec; the repo is published, the
spec is not a shipped product. Evidence level: the SPEC V1
implementation below was checker-executed **8/8 OK** in the Cycle 23 Dropbox
check, with module hashes matching the author's claims. The EDE muted-proof
harness was host-executed **20/20** in the Cycle 26 check; its graduation
label remains `UNPROVEN_IN_QUIET` until a real quiet window exists.

## Files

| File | What | Graded SHA-256 |
|---|---|---|
| `bottleneck_radar_sumcode_v1.py` | SPEC V1 signal engine (S1–S6, firing contract) | `9dc0937d…` ✓ matches record |
| `escalation_dampening_engine.py` | Standalone EDE: alert budgets, consequence-weighted escalation, FP receipts | `81b0f150…` ✓ matches record |
| `test_bottleneck_radar_spec_v1.py` | Unit suite for both modules | `f91ab44a…` ✓ matches record |
| `ede_muted_proof_harness_v1_20261230.mjs` | Thread D muted-proof harness for the EDE | `a05de8a2…` (file as dropped) |
| `ede_muted_proof_harness_v1_20261230.test.mjs` | Harness tests | `63bcb5b3…` (file as dropped) |
| `history/bottleneck_radar_sumcode.py` + tests | v0 implementation (Cycle 22: PASS as v0-class) | no hash was recorded at grade time |
| `docs/` | Verity-side probe + SPEC V1 documents | — |

## Run the tests

```bash
python3 -m unittest test_bottleneck_radar_spec_v1 -v
node --test ede_muted_proof_harness_v1_20261230.test.mjs
```

## Known gaps

- The Radar/EDE are read-only by design; no adapter writes anywhere.
- Muted-proof graduation is `UNPROVEN_IN_QUIET` — by the harness's own rules,
  not an oversight.

> **License: MIT.** The `LICENSE` file in this repo is MIT, staged
> 2026-12-29 and published with this repo at
> github.com/BrandonDucar/bottleneck-radar.

## Provenance

Staged locally 2026-12-29 from the graded DreamNet thread artifacts of
2026-12-30 (Cycles 20–26). Code was extracted from the markdown drops exactly
as graded; every file whose graded SHA-256 was on record reproduces that hash
byte-for-byte (see the staging packet). The source drops in
`~/workspace/dreamnet/dropbox-check-20261229/` remain the graded record.
This repo is published at github.com/BrandonDucar/bottleneck-radar.
