"""Audit staffed capacity against synthetic ward stays. Python 3.10+."""

import argparse
import html
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("timestamps must be ISO 8601 strings")
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.utcoffset() is None:
        raise ValueError(f"timestamp needs a UTC offset: {value}")
    return instant.astimezone(timezone.utc)


def analyze(data):
    wards = data["staffed_beds"]
    if not isinstance(wards, dict) or not wards or any(
        type(beds) is not int or beds <= 0 for beds in wards.values()
    ):
        raise ValueError("each ward needs a positive integer staffed-bed count")
    start, end = (timestamp(data["window"][key]) for key in ("start", "end"))
    if end <= start:
        raise ValueError("the reporting window must have positive duration")

    changes = {ward: defaultdict(int) for ward in wards}
    encounters = defaultdict(list)
    for stay in data["stays"]:
        encounter, ward = stay["encounter"], stay["ward"]
        if not isinstance(encounter, str) or not encounter.strip():
            raise ValueError("each stay needs an encounter identifier")
        if ward not in wards:
            raise ValueError(f"unknown ward: {ward}")
        arrival = timestamp(stay["in"])
        departure = timestamp(stay["out"]) if stay["out"] is not None else None
        if departure is not None and departure <= arrival:
            raise ValueError(f"stay has nonpositive duration: {encounter}")
        encounters[encounter].append((arrival, departure))
        left, right = max(start, arrival), min(end, departure or end)
        if left < right:
            changes[ward][left] += 1
            changes[ward][right] -= 1

    for encounter, intervals in encounters.items():
        intervals.sort(key=lambda interval: interval[0])
        for (_, previous_end), (next_start, _) in zip(intervals, intervals[1:]):
            if previous_end is None or next_start < previous_end:
                raise ValueError(f"overlapping stays for encounter {encounter}")

    window_seconds = (end - start).total_seconds()
    results = []
    for name, beds in sorted(wards.items()):
        events = changes[name]
        instants = sorted({start, end, *events})
        census = peak = 0
        occupied = over = excess = 0.0
        segments = []
        for left, right in zip(instants, instants[1:]):
            census += events[left]
            duration = (right - left).total_seconds()
            peak = max(peak, census)
            occupied += census * duration
            if census > beds:
                over += duration
                excess += (census - beds) * duration
            if segments and segments[-1]["census"] == census:
                segments[-1]["end"] = right.isoformat()
            else:
                segments.append({"start": left.isoformat(), "end": right.isoformat(), "census": census})
        results.append({
            "ward": name,
            "staffed_beds": beds,
            "peak_census": peak,
            "occupied_bed_hours": round(occupied / 3600, 3),
            "occupancy_pct": round(100 * occupied / (beds * window_seconds), 2),
            "hours_over_capacity": round(over / 3600, 3),
            "excess_bed_hours": round(excess / 3600, 3),
            "intervals": segments,
        })
    return {"window": {"start": start.isoformat(), "end": end.isoformat()}, "wards": results}


def table(report):
    headings = ("Ward", "Beds", "Peak", "Bed-hours", "Occupancy", "Hours over", "Excess bed-h")
    rows = [headings]
    for ward in report["wards"]:
        rows.append((
            ward["ward"], str(ward["staffed_beds"]), str(ward["peak_census"]),
            f"{ward['occupied_bed_hours']:.2f}", f"{ward['occupancy_pct']:.2f}%",
            f"{ward['hours_over_capacity']:.2f}", f"{ward['excess_bed_hours']:.2f}",
        ))
    return rows


def html_report(report):
    rows = table(report)
    header = "".join(f'<th scope="col">{name}</th>' for name in rows[0])
    body = "".join("<tr>" + "".join(f"<td>{html.escape(cell)}</td>" for cell in row) + "</tr>" for row in rows[1:])
    detail = []
    for ward in report["wards"]:
        items = []
        for point in ward["intervals"]:
            label = f"{point['start'][0:16].replace('T', ' ')} to {point['end'][0:16].replace('T', ' ')} UTC"
            items.append(f"<li>{label} &middot; {point['census']} occupied beds</li>")
        detail.append(f"<details><summary>{html.escape(ward['ward'])} census intervals</summary><ul>{''.join(items)}</ul></details>")
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>WardFlow | Staffed capacity</title>
<style>body{{font:16px/1.55 system-ui;color:#16342d;background:#f5f8f4;margin:0}}main{{max-width:64rem;margin:3rem auto;padding:0 1.25rem}}h1{{font-size:clamp(2.2rem,5vw,4rem);line-height:1.05;margin:.5rem 0 1rem}}small{{color:#32664e;font-weight:700}}section{{overflow-x:auto}}table{{border-collapse:collapse;min-width:42rem;width:100%;background:white}}th,td{{text-align:right;padding:.7rem;border-bottom:1px solid #c5d7cd}}th:first-child,td:first-child{{text-align:left}}thead{{background:#174d3a;color:white}}details{{border-bottom:1px solid #b9cdc1;padding:.6rem 0}}summary{{cursor:pointer;font-weight:650}}</style>
<main><small>WardFlow / Capacity audit</small><h1>Staffed capacity</h1>
<p>{report['window']['start']} through {report['window']['end']}</p>
<section><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></section>
<p>Hours over counts time above staffed capacity. Excess bed-hours weights each such hour by the number of additional occupied beds.</p>
<h2>Interval audit</h2>{''.join(detail)}</main></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--format", choices=["table", "json", "html"], default="table")
    parser.add_argument("--output", type=Path, help="write the report to a file")
    args = parser.parse_args()
    try:
        report = analyze(json.loads(args.dataset.read_text(encoding="utf-8")))
        if args.format == "json":
            rendered = json.dumps(report, indent=2)
        elif args.format == "html":
            rendered = html_report(report)
        else:
            rows = table(report)
            widths = [max(map(len, col)) for col in zip(*rows)]
            rendered = "\n".join("  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip() for row in rows)
        if args.output:
            args.output.write_text(rendered + "\n", encoding="utf-8")
        else:
            print(rendered)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"wardflow: {error}\n")


if __name__ == "__main__":
    main()
