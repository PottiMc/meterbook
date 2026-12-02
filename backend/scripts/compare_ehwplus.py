"""Compare yearly totals computed by Meterbook with reference values from EHW+.

Usage: uv run python scripts/compare_ehwplus.py <ehw-export.json> <reference.json>
Both files contain personal data and stay outside the repository.

The reference file maps a meter kind to years, each with the values shown by EHW+:
``{"electricity": {"2024": {"kwh": 3500.0, "eur": 1150.0}, "2025": {"to_date_kwh": 2900.0}}}``.
``to_date_kwh`` marks a year that is not complete yet (its costs are not compared); the older
key ``bisher_kwh`` is read as well. Keys starting with ``_`` are ignored.
"""

import json
import sys
from datetime import date

from meterbook.domain.statistics import chain, chain_series, range_result
from meterbook.importers import ehwplus


def main(export_path: str, reference_path: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    result = ehwplus.parse(open(export_path, encoding="utf-8").read())
    reference = json.load(open(reference_path, encoding="utf-8"))
    print(json.dumps(result.summary(), default=str, ensure_ascii=False))
    for w in result.warnings:
        print("  !", w)
    for kind, years in reference.items():
        if kind.startswith("_"):
            continue
        current = next(m for m in result.meters if m.kind.value == kind and not m.retired)
        meters = chain(result.meters, current.key)
        series = chain_series(meters)
        print(f"\n{kind}: chain {[m.name + (' (retired)' if m.retired else '') for m in meters]}")
        print(f"{'Year':>6} {'kWh':>9} {'EHW+':>8} {'Δ%':>6} {'€':>9} {'EHW+':>9} {'Δ%':>6}  energy / base / bonus")
        for year, ref in years.items():
            y = int(year)
            end = min(date(y, 12, 31), series.last.date()) if series.last else date(y, 12, 31)
            r = range_result(series, meters[-1], result.contracts, date(y, 1, 1), end)
            partial = ref.get("to_date_kwh", ref.get("bisher_kwh"))  # "bisher_kwh": key of older reference files
            ref_kwh = partial if partial is not None else ref["kwh"]
            ref_eur = ref.get("eur") if partial is None else None
            dk = (r.consumption / ref_kwh - 1) * 100
            line = f"{y:>6} {r.consumption:9.1f} {ref_kwh:8.1f} {dk:6.1f} {r.costs.total:9.2f}"
            if ref_eur:
                line += f" {ref_eur:9.2f} {(r.costs.total / ref_eur - 1) * 100:6.1f}"
            else:
                line += f" {'':>9} {'':>6}"
            c = r.costs
            line += f"  {c.energy:.2f} / {c.base:.2f} / {c.bonus:.2f}"
            print(line)


if __name__ == "__main__":
    main(*sys.argv[1:3])
