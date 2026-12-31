# Playback measurements

## Playback profiles

- `SW` (Uncapped) uses the software decoder without a CPU quota.
- `Half` (½ CPU) uses the software decoder with a shared 50% CPU quota.
- `HW` requests hardware video decode without a CPU quota.

| Report column | Definition |
|---|---|
| FPS | Visible frame changes per second |
| First ms | Time from the open request to the first visible frame |
| p95 ms | The 95th percentile of the intervals between visible updates |
| CPU % | Total CPU use for the playback scope. One logical CPU at full use gives 100%. |
| GPU % | Mean use of the entire GPU across all applications |

A dash indicates an unavailable value. `Insufficient` indicates too few valid samples.
An exclamation mark indicates a measurement issue.

## Audio offset

The offset is positive if the flash follows the tone and negative if it precedes the tone.
