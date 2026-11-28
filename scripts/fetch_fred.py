"""Fetch US / global indicators from FRED into data/live.json.

Rows are keyed by the indicator names used in the dashboard table, so the site
replaces the static research values with these live ones.
A value is marked stale when its latest observation is older than the series' allowed age.
Note: ICE's DXY is licensed data; we use the Fed's Nominal Broad U.S. Dollar Index (DTWEXBGS) and label it as such.
"""
from datetime import date

from common import env, http_json, load, now_bkk, save, set_status

FRED = "https://api.stlouisfed.org/fred/series/observations"


def obs(key, series, n=14):
    j = http_json(FRED, {"series_id": series, "api_key": key, "file_type": "json", "sort_order": "desc", "limit": n})
    out = [(o["date"], float(o["value"])) for o in j.get("observations", []) if o["value"] not in (".", "")]
    if not out:
        raise RuntimeError(f"{series}: no observations")
    return out  # newest first


def age_days(d):
    return (now_bkk().date() - date.fromisoformat(d)).days


def main():
    key = env("FRED_KEY")
    live = load("live.json", {}) or {}
    live.setdefault("research_asof", "2026-11-28")
    rows = live.setdefault("rows", {})
    errors = []

    def daily(name, series, label, fmt, max_age=10):
        try:
            o = obs(key, series)
            rows[name] = {"label": label, "v": fmt(o[0][1]), "prev": fmt(o[1][1]), "date": o[0][0],
                          "src": f"FRED {series}", "stale": age_days(o[0][0]) > max_age}
        except Exception as e:
            errors.append(str(e))

    daily("US Dollar Index (DXY)", "DTWEXBGS", "USD Broad Index (Fed) — ใช้แทน DXY", lambda v: f"{v:.2f}")
    daily("US 10Y Treasury Yield", "DGS10", None, lambda v: f"{v:.2f}%")
    daily("Brent Crude", "DCOILBRENTEU", None, lambda v: f"${v:.2f}", max_age=14)

    try:  # target range
        lo, hi = obs(key, "DFEDTARL", 3), obs(key, "DFEDTARU", 3)
        rows["Federal Funds Rate"] = {"v": f"{lo[0][1]:.2f}–{hi[0][1]:.2f}%", "prev": None, "date": hi[0][0],
                                      "src": "FRED DFEDTARL/DFEDTARU", "stale": age_days(hi[0][0]) > 10}
    except Exception as e:
        errors.append(str(e))

    def monthly_mom(name, series):
        try:
            o = obs(key, series, 4)  # newest first, monthly
            mom = (o[0][1] / o[1][1] - 1) * 100
            prev = (o[1][1] / o[2][1] - 1) * 100
            rows[name] = {"v": f"{mom:+.1f}% m/m", "prev": f"{prev:+.1f}%", "date": o[0][0][:7],
                          "src": f"FRED {series}", "stale": age_days(o[0][0]) > 75}
        except Exception as e:
            errors.append(str(e))

    monthly_mom("US CPI (m/m)", "CPIAUCSL")
    monthly_mom("US PCE", "PCEPI")

    live["fred_updated"] = now_bkk().isoformat(timespec="minutes")
    save("live.json", live)
    set_status("fred", not errors, "; ".join(errors) or "ok")
    print("FRED done", errors or "")


if __name__ == "__main__":
    main()
