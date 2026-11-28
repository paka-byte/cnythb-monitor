"""Auto-update China / Thailand / central-bank figures and unconfirmed calendar dates.

How it stays honest
-------------------
1. Gemini (free tier) searches the web with Google Search grounding and proposes the latest release for each item.
2. We do NOT trust it. For every proposed figure the script downloads the cited page itself and checks that
   - the page really contains the headline number(s),
   - the sentence Gemini says it read really is on the page and contains the headline number,
   - the release date is newer than what we hold and not in the future,
   - the number is inside a plausible range for that indicator.
3. Passed  -> stored with its source link and release date (shown on the site, marked as automatic).
   Failed  -> the old figure is kept; if it is older than its allowed age it is shown as STALE.
Nothing here can invent a number: a figure that cannot be found on its source page is never used.
Known limit: it cannot tell if Gemini picked the wrong line on a page that really contains the number
(e.g. last month's figure). The sentence check reduces this but does not remove it.
"""
import html
import json
import re
import sys
import time
import urllib.request
from datetime import date, timedelta

from common import DATA, env, http_json, load, now_bkk, save, set_status

MODEL_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
UA = "Mozilla/5.0 (compatible; cnythb-monitor/1.0; +https://cnythb-monitor.netlify.app)"
GK = {"china": "cn", "thailand": "th", "us": "gl"}


def S(id, group, row, ask, v, prev, cons, label, src, pub, max_age, rng=None):
    return dict(id=id, group=group, row=row, ask=ask, v=v, prev=prev, cons=cons, date=label, src=src,
                published=pub, max_age=max_age, rng=rng)


# `row` = name of the row in the dashboard's driver table (None = not shown in the table, kept as a note for the AI)
SPECS = [
    S("cn_gdp", "china", "China GDP (y/y)", "China real GDP growth, year-on-year, latest quarter (NBS)", "4.5%", "4.3% (Q2)", "4.4%", "Q3 · 19 Oct", "NBS", "2026-10-19", 120, (-5, 15)),
    S("cn_pmi", "china", "Manufacturing PMI (NBS)", "China official NBS manufacturing PMI, latest month", "49.3", "50.1", "50.0", "Oct · 31 Oct", "NBS", "2026-10-31", 50, (35, 65)),
    S("cn_cpi", "china", "CPI (y/y)", "China CPI year-on-year, latest month (NBS)", "0.7%", "0.9%", "0.8%", "Oct · 9 Nov", "NBS", "2026-11-09", 50, (-5, 15)),
    S("cn_ppi", "china", "PPI (y/y)", "China PPI year-on-year, latest month (NBS)", "5.7%", "5.0%", "5.3%", "Oct · 9 Nov", "NBS", "2026-11-09", 50, (-15, 20)),
    S("cn_retail", "china", "Retail Sales (y/y)", "China retail sales year-on-year, latest month (NBS)", "0.4%", "1.1%", "0.8%", "Oct · 16 Nov", "NBS", "2026-11-16", 50, (-15, 25)),
    S("cn_ip", "china", "Industrial Production (y/y)", "China industrial production year-on-year, latest month (NBS)", "4.8%", "5.5%", "5.3%", "Oct · 16 Nov", "NBS", "2026-11-16", 50, (-10, 20)),
    S("cn_trade", "china", "Exports / Imports (y/y)", "China exports and imports year-on-year in USD terms, latest month (customs/GAC). Format v as '+X% / +Y%'", "+35.2% / +41.6%", "+36.3% / —", "—", "Oct · 10 Nov", "GAC", "2026-11-10", 50),
    S("cn_bal", "china", "Trade Balance", "China monthly trade surplus in USD, latest month (customs/GAC). Format v like '$105.3bn'", "$105.3bn", "$133.5bn", "—", "Oct · 10 Nov", "GAC", "2026-11-10", 50),
    S("cn_home", "china", "Property: new home prices (y/y)", "China new home prices year-on-year, 70-city average, latest month (NBS)", "-2.4%", "-2.8%", "—", "Oct · 16 Nov", "NBS", "2026-11-16", 50, (-15, 10)),
    S("cn_res", "china", "FX Reserves", "China foreign-exchange reserves, latest month-end (SAFE). Format v like '$3.4052T'", "$3.4052T", "$3.4003T", "—", "Oct · 7 Nov", "SAFE", "2026-11-07", 50),
    S("th_gdp", "thailand", "Thailand GDP (y/y)", "Thailand real GDP growth year-on-year, latest quarter (NESDC)", "2.9%", "2.4% (Q2)", "3.0%", "Q3 · 16 Nov", "NESDC", "2026-11-16", 120, (-8, 12)),
    S("th_cpi", "thailand", "Headline CPI (y/y)", "Thailand headline CPI year-on-year, latest month (Ministry of Commerce)", "3.90%", "2.82%", "3.33%", "Oct · 6 Nov", "MOC", "2026-11-06", 50, (-5, 12)),
    S("th_bot", "thailand", "BOT Policy Rate", "Bank of Thailand one-day repurchase policy rate after the latest MPC meeting", "1.00%", "1.00%", "—", "28 Oct", "BOT", "2026-10-28", 75, (0, 8)),
    S("th_ca", "thailand", "Current Account", "Thailand current account balance, latest period published by BOT or NESDC. Format v like '+$1.4bn'", "+$1.4bn", "—", "—", "Q3 · 16 Nov", "NESDC", "2026-11-16", 75),
    S("th_trade", "thailand", "Exports / Imports (y/y)", "Thailand exports and imports year-on-year in USD, latest month (Ministry of Commerce). Format v as '+X% / +Y%'", "+24.0% / +50.4%", "+24.3% / —", "—", "Sep · 26 Oct", "MOC", "2026-10-26", 50),
    S("th_tour", "thailand", "Tourism", "Thailand foreign tourist arrivals and tourism receipts, latest period (NESDC or Ministry of Tourism). Format v like '7.06m arrivals (-5%) / ฿359bn (+11.7%)'", "7.06m arrivals (-5%) / ฿359bn (+11.7%)", "—", "—", "Q3 · 16 Nov", "NESDC", "2026-11-16", 120),
    S("cn_fix", "china", None, "PBOC daily USD/CNY central parity (fixing): most recent value and how it compares with the market estimate", "6.7118 on 18 Nov (strongest since Jul 2022; ~460 pips weaker than model estimate 6.6654)", None, None, "", "PBOC", "2026-11-18", 10),
    S("cn_rrr", "china", None, "Any change to PBOC FX deposit reserve requirement ratio announced in the last 60 days", "FX reserve requirement ratio raised 4% -> 6% effective 15 Nov 2026", None, None, "", "PBOC", "2026-11-15", 120),
    S("cn_lpr", "china", None, "China Loan Prime Rate (1-year and 5-year) at the latest monthly fixing", "1Y 3.0% / 5Y 3.5% (Oct, 17th month unchanged); Nov 20 result not verified", None, None, "", "PBOC", "2026-10-20", 40),
    S("us_fomc", "us", None, "Date of the next FOMC meeting and the latest Fed decision", "Fed held 3.75-4.00% on 28 Oct (10-2, two dissents for a hike); next FOMC 8-9 Dec 2026", None, None, "", "Fed", "2026-10-28", 90),
    S("us_price", "us", None, "Market pricing for the next Fed move (CME FedWatch) as reported by a news outlet", "25bp hike fully priced for December (CME FedWatch via CNBC, 10 Nov)", None, None, "", "CME via news", "2026-11-10", 21),
]
BY_ID = {s["id"]: s for s in SPECS}
LABEL = {"cn_fix": "PBOC fixing", "cn_rrr": "PBOC FX RRR", "cn_lpr": "China LPR", "us_fomc": "FOMC", "us_price": "Fed pricing (CME)"}

# Unconfirmed calendar dates we try to confirm from an official page (id is stored in calendar.json timeline)
CAL_ASKS = {
    "nfp": "Official release date of the US Employment Situation (nonfarm payrolls) report for November 2026 (BLS schedule)",
    "bot_dec": "Date of the Bank of Thailand Monetary Policy Committee meeting in December 2026 (BOT calendar)",
    "lpr_dec": "Date the PBOC publishes the December 2026 Loan Prime Rate",
    "cn_gdp_q4": "Official release date of China's Q4 2026 GDP data (NBS release calendar), normally mid January 2027",
    "fed_jan": "Dates of the first FOMC meeting of 2027 (Federal Reserve calendar); give the second (decision) day",
    "bot_feb": "Date of the first Bank of Thailand MPC meeting in 2027, expected February (BOT calendar)",
}
TH_MON = ["", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
EN_MON = ["", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]


# ---------------------------------------------------------------- Gemini
def pick_models(key):
    from draft_recommendation import pick_model
    fixed = env("GEMINI_MODEL", required=False)
    return [fixed] if fixed else pick_model(key)


DEADLINE = time.time() + 9 * 60  # whole research step must finish in ~9 minutes


class QuotaError(Exception):
    pass


def gemini_call(model, key, prompt):
    """POST one grounded request; on HTTP errors raise with Google's own error message."""
    import urllib.error
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}],
                       "generationConfig": {"temperature": 0.1}}).encode()
    req = urllib.request.Request(MODEL_URL.format(model=model) + "?key=" + key, data=body,
                                 headers={"Content-Type": "application/json", "User-Agent": "cnythb-monitor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        if e.code == 429:
            raise QuotaError(f"HTTP 429 from {model}: {msg[:400]}")
        raise RuntimeError(f"HTTP {e.code} from {model}: {msg[:300]}")


DEADLINE = time.time() + 9 * 60  # whole research step must finish in ~9 minutes
QUOTA_HIT = []


def ask_gemini(key, models, prompt):
    """One grounded call. Returns (parsed_json_or_None, grounding_urls).
    A 429 means the free quota for Google Search grounding is used up or not included: stop, do not hammer."""
    last = None
    if len(QUOTA_HIT) >= 2:
        return None, []
    for model in models[:2]:
        for wait in (0, 20):
            if time.time() > DEADLINE:
                print("  time budget used up — skipping")
                return None, []
            time.sleep(wait)
            try:
                j = gemini_call(model, key, prompt)
                cand = j["candidates"][0]
                text = "".join(p.get("text", "") for p in cand["content"]["parts"])
                urls = [c["web"]["uri"] for c in cand.get("groundingMetadata", {}).get("groundingChunks", []) if "web" in c]
                m = re.search(r"\[.*\]", text, re.S)
                if not m:
                    raise ValueError("no JSON array in answer")
                return json.loads(m.group(0)), urls
            except QuotaError as e:
                print(f"  {e}")
                QUOTA_HIT.append(model)
                last = e
                break  # same quota applies to retries of this model; try the next model once
            except Exception as e:  # noqa: BLE001
                last = e
                print(f"  {model}: {e}")
    print("  Gemini gave no usable answer:", last)
    return None, []


# ---------------------------------------------------------------- page checks
_PAGES = {}


def fetch_page(url):
    if url in _PAGES:
        return _PAGES[url]
    text = ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Encoding": "identity"})
        with urllib.request.urlopen(req, timeout=25) as r:
            ctype = r.headers.get("Content-Type", "")
            if "html" in ctype or "text" in ctype or not ctype:
                raw = r.read(2_500_000)
                cs = re.search(r"charset=([\w-]+)", ctype)
                text = raw.decode(cs.group(1) if cs else "utf-8", errors="replace")
                text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", text)
                text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", text))
    except Exception as e:  # noqa: BLE001
        print(f"    page fetch failed {url[:90]}: {e}")
    text = re.sub(r"\s+", " ", text.replace(" ", " "))
    _PAGES[url] = text
    return text


def nums_of(s):
    return re.findall(r"\d+(?:\.\d+)?", (s or "").replace(",", ""))


def page_numbers(text):
    return {round(float(n), 6) for n in nums_of(text)}


def alnum(s):
    return re.sub(r"[^0-9a-z一-鿿฀-๿]+", " ", (s or "").lower()).strip()


def verify(item, spec, current_pub, today, extra_urls):
    """Return (ok, reason, url)."""
    v = str(item.get("v", "")).strip()
    if not v or not nums_of(v):
        return False, "no value", None
    try:
        pub = date.fromisoformat(str(item.get("published", ""))[:10])
    except Exception:
        return False, "no release date", None
    if pub > today:
        return False, f"release date {pub} is in the future", None
    if pub <= date.fromisoformat(current_pub):
        return False, "not newer than what we hold", None
    if spec["rng"]:
        first = float(nums_of(v)[0])
        if not spec["rng"][0] <= first <= spec["rng"][1]:
            return False, f"{first} outside plausible range {spec['rng']}", None
    quote = alnum(item.get("evidence", ""))
    if len(quote.split()) < 5:
        return False, "no usable evidence sentence", None
    cands = [u for u in [item.get("url")] + list(extra_urls)[:4] if u]
    for url in dict.fromkeys(cands):
        page = fetch_page(url)
        if not page:
            continue
        pn = page_numbers(page)
        if not all(round(float(n), 6) in pn for n in nums_of(v)):
            continue
        if quote not in alnum(page):
            continue
        if not any(round(float(n), 6) in page_numbers(item.get("evidence", "")) for n in nums_of(v)):
            continue
        return True, "ok", url
    return False, "figure/evidence sentence not found on any cited page", None


def sig_ok(text, page_nums):
    """prev/cons are kept only if their significant numbers are on the verified page."""
    sig = [n for n in nums_of(text) if "." in n or len(n) >= 3]
    return all(round(float(n), 6) in page_nums for n in sig)


# ---------------------------------------------------------------- research items
def prompt_for(specs, cur, today):
    lines = []
    for s in specs:
        c = cur[s["id"]]
        lines.append({"id": s["id"], "what": s["ask"], "currently_held": c["v"] + (f" (previous {c['prev']})" if c.get("prev") else ""),
                      "held_release_date": c["published"], "table_row": bool(s["row"])})
    return f"""You are a data researcher. Today is {today}. Use Google Search to check whether a NEWER official release exists for each item below.
Rules:
- Only report a figure you actually read on a web page. Never estimate or recall from memory. If there is no newer release than held_release_date, answer {{"id":"...","unchanged":true}}.
- Prefer official sources (stats.gov.cn, customs.gov.cn, safe.gov.cn, pbc.gov.cn, bot.or.th, commerce.go.th, nesdc.go.th, federalreserve.gov, bls.gov); otherwise a major news site whose page is openly readable (Reuters/Bloomberg are often blocked, prefer Xinhua, China Daily, Nation Thailand, Bangkok Post, CNBC).
- "published" = the date the figure was officially released (YYYY-MM-DD).
- "v" is the headline number only, in the format of currently_held (e.g. "49.3", "0.7%"). No period labels in v.
- "prev"/"cons": previous period figure and market consensus ONLY if they appear on the same page, otherwise null.
- "evidence": one sentence copied word-for-word from the page that contains the number in v (max 30 words).
- "url": the exact address of that page (not a search or redirect link).
- "label": short period/date label like "Nov · 30 Nov" or "Q4 · 15 Jan".
- For items with table_row true also give "note": {{"th": "...", "zh": "..."}} (max 14 words each, plain language) and "dir": effect on CNYTHB for a company BUYING CNY: "up" = pushes CNYTHB up (more expensive), "dn" = pushes it down, "mix" = unclear.
Return ONLY a JSON array, one object per id:
[{{"id":"","unchanged":false,"v":"","prev":null,"cons":null,"published":"YYYY-MM-DD","label":"","url":"","evidence":"","note":{{"th":"","zh":""}},"dir":"mix"}}]

ITEMS:
{json.dumps(lines, ensure_ascii=False)}"""


def run_research(key, models, today, state):
    cur = {s["id"]: state.get(s["id"]) or {k: s[k] for k in ("v", "prev", "cons", "date", "src", "published")} for s in SPECS}
    ok_n = fail_n = 0
    groups = [[s for s in SPECS if s["id"].startswith("cn_") and s["row"]],
              [s for s in SPECS if s["id"].startswith("th_")],
              [s for s in SPECS if not s["row"]]]
    called_ok = False
    for g in groups:
        print("asking Gemini about:", [s["id"] for s in g])
        arr, urls = ask_gemini(key, models, prompt_for(g, cur, today))
        if arr is None:
            continue
        called_ok = True
        for it in arr:
            spec = BY_ID.get(it.get("id"))
            if not spec or it.get("unchanged"):
                continue
            ok, why, url = verify(it, spec, cur[spec["id"]]["published"], today, urls)
            print(f"  {spec['id']}: {'ACCEPT' if ok else 'reject'} — {why}")
            if not ok:
                fail_n += 1
                continue
            page_nums = page_numbers(fetch_page(url))
            new = {"v": str(it["v"]).strip(), "published": str(it["published"])[:10], "url": url, "auto": True,
                   "prev": it.get("prev") if it.get("prev") and sig_ok(str(it["prev"]), page_nums) else None,
                   "cons": it.get("cons") if it.get("cons") and sig_ok(str(it["cons"]), page_nums) else None,
                   "date": (it.get("label") or str(it["published"])[:10])[:30], "src": spec["src"], "checked": str(today)}
            if spec["row"] and isinstance(it.get("note"), dict) and it.get("dir") in ("up", "dn", "mix"):
                new["note"] = {"th": str(it["note"].get("th", ""))[:160], "zh": str(it["note"].get("zh", ""))[:160]}
                new["dir"] = it["dir"]
            state[spec["id"]] = new
            cur[spec["id"]] = new
            ok_n += 1
    return called_ok, ok_n, fail_n


# ---------------------------------------------------------------- calendar dates
def date_on_page(d, quote_alnum, page_alnum):
    """The confirmed day and month must both appear in the evidence sentence, and that sentence on the page."""
    if quote_alnum not in page_alnum:
        return False
    month_en = EN_MON[d.month][:3]
    has_month = month_en in quote_alnum or f"{d.month}月" in quote_alnum or EN_MON[d.month] in quote_alnum
    return has_month and re.search(rf"\b{d.day}\b|{d.day}日", quote_alnum) is not None


def run_calendar(key, models, today):
    cal = load("calendar.json")
    tl = cal.get("timeline", [])
    asks = [e for e in tl if e.get("id") in CAL_ASKS and not e.get("confirmed")]
    if not asks:
        return 0
    items = [{"id": e["id"], "what": CAL_ASKS[e["id"]], "currently_assumed": e.get("iso")} for e in asks]
    prompt = f"""Today is {today}. Use Google Search to find the OFFICIAL scheduled date for each event. Report only dates you read on an official calendar page.
If you cannot find an official date, return {{"id":"...","unchanged":true}}.
Return ONLY a JSON array: [{{"id":"","unchanged":false,"date":"YYYY-MM-DD","url":"exact page address","evidence":"one sentence copied word-for-word from the page that states the date (max 30 words)"}}]
EVENTS: {json.dumps(items, ensure_ascii=False)}"""
    arr, urls = ask_gemini(key, models, prompt)
    n = 0
    for it in arr or []:
        e = next((x for x in asks if x["id"] == it.get("id")), None)
        if not e or it.get("unchanged"):
            continue
        try:
            d = date.fromisoformat(str(it.get("date"))[:10])
            anchor = date.fromisoformat(e["iso"]) if e.get("iso") else None
        except Exception:
            continue
        near = anchor is None or abs((d - anchor).days) <= 21
        q = alnum(it.get("evidence", ""))
        good = near and d >= today
        if good:
            good = False
            for url in dict.fromkeys([it.get("url")] + urls[:4]):
                page = fetch_page(url) if url else ""
                if page and date_on_page(d, q, alnum(page)):
                    good = True
                    break
        print(f"  calendar {e['id']} -> {d}: {'ACCEPT' if good else 'reject'}")
        if good:
            yr = f" {d.year}" if d.year != today.year else ""
            e["iso"] = d.isoformat()
            e["confirmed"] = True
            e["when"] = {"th": f"{d.day} {TH_MON[d.month]}{yr}", "zh": (f"{d.year}年" if yr else "") + f"{d.month}月{d.day}日"}
            n += 1
    if n:
        keys, last = [], "0000"
        for x in tl:  # undated events keep the position of the dated event before them
            last = x.get("iso") or last
            keys.append(last)
        tl[:] = [x for _, _, x in sorted(((k, i, x) for i, (k, x) in enumerate(zip(keys, tl))), key=lambda t: (t[0], t[1]))]
        save("calendar.json", cal)
    return n


# ---------------------------------------------------------------- outputs
def write_outputs(state, today, checked_ok):
    rows, stale_names, upd = {}, [], 0
    notes = {"asof": str(today), "note": "สร้างอัตโนมัติจาก research_state.json — ค่าไหนล้าสมัยจะมีเครื่องหมาย [STALE]; ส่งให้ Gemini ใช้ประกอบการร่างคำแนะนำ",
             "china": {}, "thailand": {}, "us_policy": {}}
    latest = "0000-00-00"
    for s in SPECS:
        c = state.get(s["id"]) or {k: s[k] for k in ("v", "prev", "cons", "date", "src", "published")}
        age = (today - date.fromisoformat(c["published"])).days
        stale = age > s["max_age"]
        auto = bool(c.get("auto"))
        upd += auto
        if stale:
            stale_names.append(s["row"] or LABEL[s["id"]])
        if auto:
            latest = max(latest, c["published"])
        txt = c["v"] + (f" (prev {c['prev']}" + (f", cons {c['cons']}" if c.get("cons") and c["cons"] != "—" else "") + ")" if c.get("prev") and c["prev"] != "—" else "")
        txt += f" — {c['src']} {c.get('date') or c['published']} (released {c['published']})" + (" [STALE: older than expected, treat as dated]" if stale else "")
        grp = {"us": "us_policy"}.get(s["group"], s["group"])
        notes[grp][s["id"]] = txt
        if s["row"]:
            key = f"{GK[s['group']]}:{s['row']}"
            if auto:
                rows[key] = {"v": c["v"], "prev": c.get("prev") or "—", "cons": c.get("cons") or "—", "date": c["date"], "src": c["src"],
                             "url": c.get("url"), "stale": stale, "auto": True}
                if c.get("note"):
                    rows[key]["note"], rows[key]["dir"] = c["note"], c["dir"]
            elif stale:
                rows[key] = {"stale": True}
    save("research_notes.json", notes)
    save("research_state.json", state)
    save("research_live.json", {"asof": latest if latest != "0000-00-00" else None, "checked": str(today) if checked_ok else None,
                                "updated": upd, "total": len(SPECS), "stale": stale_names, "rows": rows,
                                "sources": {s["id"]: state[s["id"]]["url"] for s in SPECS if (state.get(s["id"]) or {}).get("url")}})


def main():
    key = env("GEMINI_KEY")
    today = now_bkk().date()
    state = load("research_state.json", {}) or {}
    models = pick_models(key)
    called, ok_n, fail_n = run_research(key, models, today, state)
    cal_n = 0
    try:
        cal_n = run_calendar(key, models, today)
    except Exception as e:  # noqa: BLE001
        print("calendar step failed:", e)
    write_outputs(state, today, called)
    set_status("research", called, f"{ok_n} figures updated, {fail_n} rejected by checks, {cal_n} calendar dates confirmed")
    print(f"done: {ok_n} updated, {fail_n} rejected, {cal_n} dates confirmed")
    return 0 if called else 1


if __name__ == "__main__":
    sys.exit(main())
