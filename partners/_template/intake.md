# Partner intake

Copy this file to `partners/<login>/intake.md`, where `<login>` is your GitHub login, and fill it in. Apart from the VI
paths in the `.det`, your folder never holds frames, `capture.json`, `resources.jsonl`, paths, host names or user
names; `PARTNERS.md` says what it may hold.

## Copilot

- Agent:
- Model:

## Steps

One row per step of your kickoff issue, with times in minutes.

| Step | Estimated | Actual |
|---|---|---|
| | | |

## Hardware

- CPU:
- GPU and driver:
- RAM:
- Windows build:
- Monitors, each with resolution and refresh rate:
- LabVIEW version:
- DETT version:

## Files

- `stage6-verdict.json`: the verdict that `experiments/dett-timing/crosscheck.mjs` of the LabVIEW Benchmark Actor
  prints (schema `labview-benchmark-actor/dett-timing-verdict@1`). It holds aggregates only.
- The DETT trace `.det` from your capture run folder, only if you agree to share it: yes / no. It holds the full path of
  every VI that DETT traced and names the traced machine, `localhost` when DETT traces LabVIEW on your PC; check in
  DETT that no path shows your user name. A `.det` that names any other machine stays out.
