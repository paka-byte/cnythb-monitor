"""Render site/index.html from templates/dashboard.html and the JSON files in data/.

Subscription form URLs (Brevo hosted forms) are public links and come from
environment variables BREVO_FORM_TH / BREVO_FORM_ZH (set as GitHub Actions variables).
"""
import json
import os

from common import DATA, ROOT, SITE, load, now_bkk


def js(obj):
    # JSON is valid JS; escape "</" so data can never close the <script> tag
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def main():
    fx = load("fx.json") or load("fx_seed.json")
    if not fx.get("SPREAD"):
        cny, cnh = dict(fx["USDCNY"]), dict(fx["USDCNH"])
        fx["SPREAD"] = [[d, round((cnh[d] - cny[d]) * 10000)] for d in sorted(cny) if d in cnh]
    rec = load("recommendation.json")
    live = load("live.json", {"research_asof": "2026-11-28", "rows": {}})
    rl = load("research_live.json")
    if rl:  # automatically updated China/Thai figures (each already checked against its source page)
        live.setdefault("rows", {}).update(rl.get("rows", {}))
        live["research_asof"] = rl.get("asof") or live.get("research_asof")
        live["research"] = {k: rl.get(k) for k in ("asof", "checked", "updated", "total", "stale")}
    cal = load("calendar.json")
    factors = load("factors.json", {"asof": "", "factors": []})
    sub = {"th": os.environ.get("BREVO_FORM_TH", ""), "zh": os.environ.get("BREVO_FORM_ZH", "")}
    built = now_bkk().strftime("%Y-%m-%d %H:%M") + " (BKK)"

    html = (ROOT / "templates" / "dashboard.html").read_text(encoding="utf-8")
    for k, v in {"__DATA__": fx, "__REC__": rec, "__LIVE__": live, "__CAL__": cal, "__SUB__": sub, "__FACTORS__": factors, "__BUILT__": built}.items():
        assert k in html, f"placeholder {k} missing from template"
        html = html.replace(k, js(v))
    SITE.mkdir(exist_ok=True)
    (SITE / "index.html").write_text(html, encoding="utf-8")
    print("built site/index.html", len(html), "bytes")


if __name__ == "__main__":
    main()
