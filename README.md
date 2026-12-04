# WardFlow

WardFlow reconstructs a hospital census from ward stays and measures when occupancy exceeds staffed capacity. A shift can average below capacity while still running out of beds for several hours. The included synthetic shift demonstrates that difference with six fictional encounters and a transfer between wards.

## Run the audit

Python 3.10 or newer. Everything runs locally with the standard library.

```sh
python wardflow.py sample.json
python wardflow.py sample.json --format html --output report.html
python wardflow.py sample.json --format json --output audit.json
python -m unittest -v
```

Open `report.html` to expand each ward's census timeline. The JSON report exposes the same constant-census intervals and aggregate metrics for downstream checks.

## Example shift

The fixture covers 08:00–16:00 UTC on January 12, 2026.

| Ward | Staffed beds | Peak census | Occupied bed-hours | Average occupancy | Hours over capacity | Excess bed-hours |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Observation | 2 | 4 | 15 | 93.75% | 2 | 3 |
| Step-down | 2 | 3 | 14 | 87.50% | 1.5 | 1.5 |

Observation exceeds two beds from 09:00 until 11:00. It runs one bed over for half an hour, two beds over for one hour, and one bed over for another half hour. This adds up to two hours over capacity and three excess bed-hours, even though the shift-wide occupancy is under 100%.

## Data contract and calculation

[The sample input](sample.json) defines the reporting window, staffed beds per ward, and a series of stays. Each stay identifies an encounter, a ward, an arrival, and a departure. A null departure marks an open stay. Use timestamps with explicit time zone offsets. Ward capacity must be a positive integer and stays under the same encounter identifier must never overlap.

1. Validate every stay, normalize timestamps to UTC, and clip stays to the reporting window.
2. Count each arrival at its timestamp and release each bed at its departure timestamp. Processing simultaneous changes together permits a transfer at the moment another stay ends.
3. Between consecutive timestamps, multiply the census by interval length to accumulate occupied bed-hours. Divide this total by staffed bed-hours for average occupancy.
4. Accumulate time when census exceeds capacity. Weight that time by the number of excess beds to obtain excess bed-hours. The audit preserves full timestamp boundaries, including periods with zero census.

Sorting dominates runtime at O(n log n) for n stays. The example assumes fixed staffing per ward throughout the window. It illustrates operations analytics using fictional data and measures physical bed occupancy only. It does not estimate staffing needs or clinical acuity.

## Verification

### Query a published shift with SQLite

Run `python census_store.py census.db import sample.json`, then
`python census_store.py census.db lookup Observation 2026-01-12T09:30:00Z`.
The lookup returns four occupied beds and two staffed beds. It uses the index
on ward and interval start. Intervals include the start and exclude the end.
Importing the same reporting window replaces its rows in one transaction.
An overlapping window for the same ward is rejected. A query outside coverage
returns JSON null.

The test suite checks the hand-calculated totals, same-time transfers, overlapping stays, open stays, timezone normalization, empty wards, exact reporting boundaries, invalid inputs, and HTML escaping.
