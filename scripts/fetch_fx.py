"""Fetch daily closes for CNYTHB, USDTHB, USDCNY, USDCNH from Alpha Vantage and merge into data/fx.json.

Free tier: 25 requests/day, 1 request/second. This script uses 4 requests per run.
If a pair fails, the previous history is kept and status.json records the failure,
so the site shows the last real close rather than an invented one.
"""
import time

from common import env, http_json, load, save, set_status

PAIRS = {"CNYTHB": ("CNY", "THB"), "USDTHB": ("USD", "THB"), "USDCNY": ("USD", "CNY"), "USDCNH": ("USD", "CNH")}
KEEP_DAYS = 400


def main():
    key = env("ALPHAVANTAGE_KEY")
    fx = load("fx.json") or load("fx_seed.json") or {}
    errors = []
    for name, (a, b) in PAIRS.items():
        try:
            j = http_json("https://www.alphavantage.co/query", {
                "function": "FX_DAILY", "from_symbol": a, "to_symbol": b, "outputsize": "compact", "apikey": key})
            series = j.get("Time Series FX (Daily)")
            if not series:
                raise RuntimeError(j.get("Note") or j.get("Information") or j.get("Error Message") or "empty response")
            merged = {d: v for d, v in fx.get(name, [])}
            for d, row in series.items():
                merged[d] = round(float(row["4. close"]), 5)
            fx[name] = sorted(merged.items())[-KEEP_DAYS:]
        except Exception as e:  # keep old data for this pair
            errors.append(f"{name}: {e}")
        time.sleep(1.5)

    # derived CNH-CNY spread in pips, only where both closes exist for the same day
    cny, cnh = dict(fx.get("USDCNY", [])), dict(fx.get("USDCNH", []))
    fx["SPREAD"] = [[d, round((cnh[d] - cny[d]) * 10000)] for d in sorted(cny) if d in cnh]
    fx = {k: [list(x) for x in v] for k, v in fx.items()}
    save("fx.json", fx)
    set_status("fx", not errors, "; ".join(errors) or f"last close {fx['CNYTHB'][-1][0]}")
    print("FX done", errors or "")


if __name__ == "__main__":
    main()
