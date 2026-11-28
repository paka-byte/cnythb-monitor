"""Shared helpers for the CNYTHB monitor pipeline."""
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"
BKK = timezone(timedelta(hours=7))


def now_bkk() -> datetime:
    return datetime.now(BKK)


def load(name, default=None):
    p = DATA / name
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def env(name, required=True):
    v = os.environ.get(name, "").strip()
    if required and not v:
        raise SystemExit(f"Missing environment variable / GitHub secret: {name}")
    return v


def http_json(url, params=None, headers=None, body=None, method=None, retries=3, timeout=40):
    """GET (or POST when body is given) returning parsed JSON. Retries on network errors."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    data = None
    hdrs = {"User-Agent": "cnythb-monitor/1.0", "Accept": "application/json"}
    hdrs.update(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode()
                return json.loads(raw) if raw else {}
        except Exception as e:  # noqa: BLE001 - we want to retry any failure
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"Request failed after {retries} tries: {url.split('?')[0]} — {last}")


def set_status(key, ok, detail=""):
    """Record what each fetcher did, so the site and email can say what is fresh."""
    st = load("status.json", {})
    st[key] = {"ok": ok, "detail": detail, "at": now_bkk().isoformat(timespec="minutes")}
    save("status.json", st)
