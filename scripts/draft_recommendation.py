"""Ask Gemini (free tier) to DRAFT today's recommendation from public data only.

Safety rules built in:
- Only public market/macro data is sent. Company figures never leave the viewer's browser.
- If every automatic check passes, the draft is published straight away with status
  "auto_published" and is labelled on the site and in the email as an AI draft not reviewed by a person.
- If any check fails, it is NOT published: the workflow opens a Pull Request for a person to review,
  and the site and email keep the previous recommendation.
- Every number in the draft is checked against the input data.
- No scores or probability percentages are allowed (dashboard principle).
"""
import json
import re
import sys
import time

from common import DATA, env, http_json, load, now_bkk

MODEL_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
ALLOWED_COVER = {0, 25, 50, 75, 100}

RULES = """You are an FX research analyst for a Thai company that buys CNY to pay Chinese suppliers.
Write today's CNYTHB purchase recommendation in BOTH Thai (th) and Simplified Chinese (zh).

Hard rules:
1. Use ONLY facts and numbers present in INPUT_DATA. Never invent prices, data, dates or events.
   If something you would need is missing, say so in plain words instead of guessing.
2. Do NOT use scores, ratings, weights, or probability percentages of any kind.
3. Explain cause and effect: event -> data -> market implication -> effect on CNYTHB.
4. Perspective: the company BUYS CNY. CNYTHB up = more expensive for us.
5. Choose the action from: BUY CNY, BUY PARTIALLY, WAIT, HOLD, REVIEW HEDGING POSITION.
6. "cover" values (share of each horizon's net unhedged CNY to buy now) must each be one of 0, 25, 50, 75, 100.
7b. plain_why_half answers "why not buy ALL of it now?": each item must state a concrete risk or cost of buying 100% today
   (e.g. CNYTHB falls after a named upcoming event and we have overpaid, an unresolved decision, payment amounts not yet certain).
   Do not list background facts that do not argue for waiting. max ~25 words each.
7c. plain_triggers = "what would make us change our mind": exactly 3 forward-looking conditions in the form
   "if <outcome of an upcoming event or a CNYTHB level> -> <what we do: buy more / keep waiting / review>".
   Use only events in INPUT_DATA.calendar that are after today, and levels from your scenario_levels. Never describe past changes here.
7a. factors: 5-6 drivers of CNYTHB for executives; effect "up" = makes CNY more expensive for us, "down" = cheaper, "mixed" = unclear.
    Start from INPUT_DATA.factors and update "now" with the latest data only.
7. plain_* fields are for executives: short, no jargon, max ~20 words each, exactly 3 items per language.
8. review_date must be an ISO date after today and should follow the next HIGH impact event in the calendar.
9. scenario_levels are illustrative CNYTHB levels for sizing cost impact (not forecasts): bear < base[0] <= base[1] < bull,
   all within about 1%–5% of the latest CNYTHB close. Do not reuse the 1-year high/low as scenario levels.
10a. Items in research_status.stale (and notes tagged [STALE]) are out of date: never present them as current; say they are dated.
10. If the data is too thin or stale to support a view, set action to "INSUFFICIENT DATA — HOLD CURRENT PLAN" and explain.
Return ONLY JSON matching OUTPUT_SCHEMA."""

SCHEMA = {
    "action": {"th": "str", "zh": "str"}, "action_sub": {"th": "str", "zh": "str"}, "verb": {"th": "str", "zh": "str"},
    "review_date": "YYYY-MM-DD", "review": {"th": "str", "zh": "str"}, "plain_when": {"th": "str", "zh": "str"},
    "cover": {"c1": 0, "c3": 0, "c6": 0, "c12": 0},
    "why": [{"th": "str", "zh": "str"}], "risks": [{"th": "str", "zh": "str"}],
    "plain_why": {"th": ["str"], "zh": ["str"]}, "plain_why_half": {"th": ["str"], "zh": ["str"]},
    "plain_change": {"th": ["str"], "zh": ["str"]},
    "plain_triggers": {"th": ["str"], "zh": ["str"]},
    "scenario_levels": {"bear": 0.0, "base": [0.0, 0.0], "bull": 0.0},
    "changes_vs_previous": {"th": "str", "zh": "str"},
    "factors": [{"name": {"th": "str", "zh": "str"}, "now": {"th": "str", "zh": "str"}, "effect": "up|down|mixed"}],
}


def fx_summary(fx):
    out = {}
    for k in ("CNYTHB", "USDTHB", "USDCNY", "USDCNH"):
        s = fx.get(k) or []
        if len(s) < 2:
            continue
        last = s[-1][1]
        def chg(n):
            a = s[max(0, len(s) - 1 - n)][1]
            return round((last / a - 1) * 100, 2)
        out[k] = {"last_close": last, "date": s[-1][0], "chg_pct_1d": chg(1), "chg_pct_1w": chg(5),
                  "chg_pct_1m": chg(21), "chg_pct_3m": chg(63), "high_1y": max(v for _, v in s[-260:]),
                  "low_1y": min(v for _, v in s[-260:])}
    return out


def pick_model(key):
    """Model names change over time: ask the API which Flash models this key can use and take the newest."""
    j = http_json("https://generativelanguage.googleapis.com/v1beta/models", params={"key": key, "pageSize": 200})
    names = [m["name"].split("/", 1)[1] for m in j.get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    bad = ("lite", "image", "tts", "live", "audio", "embedding", "thinking", "exp", "preview")
    flash = [n for n in names if "flash" in n and not any(b in n for b in bad)] or [n for n in names if "flash" in n]
    if not flash:
        raise RuntimeError(f"no Flash model available to this key; models: {names[:20]}")
    def ver(n):
        return [int(x) for x in re.findall(r"\d+", n)] or [0]
    ranked = sorted(flash, key=ver, reverse=True)
    # newest models are often overloaded (503): also try older stable Flash models, then Flash-Lite
    lite = sorted([n for n in names if "flash" in n and "lite" in n and not any(b in n for b in bad[1:])], key=ver, reverse=True)
    order = list(dict.fromkeys(ranked[:2] + [n for n in ranked if "2.5" in n or "2.0" in n][:2] + ranked[2:5] + lite[:1]))
    print("Gemini models to try:", order)
    return order


def numbers(text):
    return set(re.findall(r"\d+(?:[.,]\d+)?", text))


def main():
    key = env("GEMINI_KEY")
    fixed = env("GEMINI_MODEL", required=False)
    models = [fixed] if fixed else pick_model(key)
    today = now_bkk().date().isoformat()
    prev = load("recommendation.json")
    inp = {"today": today, "fx": fx_summary(load("fx.json") or load("fx_seed.json")),
           "live_indicators": (load("live.json") or {}).get("rows", {}),
           "research_notes_asof": (load("live.json") or {}).get("research_asof"),
           "research_notes": load("research_notes.json", {}),
           "research_status": {k: (load("research_live.json") or {}).get(k) for k in ("checked", "updated", "total", "stale")},
           "calendar": load("calendar.json"), "factors": load("factors.json", {}), "data_status": load("status.json", {}),
           "previous_recommendation": {k: prev.get(k) for k in ("date", "action", "cover", "review_date", "why", "risks")}}
    prompt = f"{RULES}\n\nOUTPUT_SCHEMA:\n{json.dumps(SCHEMA, ensure_ascii=False)}\n\nINPUT_DATA:\n{json.dumps(inp, ensure_ascii=False)}"
    feedback = ""
    for attempt in range(3):  # redraft when a check fails, so one slip does not leave the site stale
        j, last = None, None
        for model in models:  # free tier is often busy (503): wait and retry, then fall back to the next model
            for wait in (0, 25):
                time.sleep(wait)
                try:
                    j = http_json(MODEL_URL.format(model=model), params={"key": key}, retries=1, timeout=120, body={
                        "contents": [{"parts": [{"text": prompt + feedback}]}],
                        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}})
                    break
                except Exception as e:
                    last = e
                    print(f"{model}: {e}")
            if j:
                print("used model:", model)
                break
        if not j:
            raise RuntimeError(f"Gemini unavailable after retries: {last}")
        text = j["candidates"][0]["content"]["parts"][0]["text"]
        draft = json.loads(text)

        problems = []
        for k in SCHEMA:
            if k not in draft:
                problems.append(f"missing field: {k}")
        for k, v in (draft.get("cover") or {}).items():
            if v not in ALLOWED_COVER:
                problems.append(f"cover {k}={v} not in {sorted(ALLOWED_COVER)}")
        if str(draft.get("review_date", "")) <= today:
            problems.append(f"review_date {draft.get('review_date')} is not after today")
        if re.search(r"\b(score|probability|likelihood|คะแนน|ความน่าจะเป็น|概率|评分)\b", text, re.I):
            problems.append("draft mentions scores/probabilities — not allowed")

        # every number in the draft must be traceable to the input: the same value (33.9 == 33.90),
        # a unit change (bn -> 亿 is x10, % points), or the gap between two input figures (e.g. 4.00 - 1.00)
        def val(s):
            return round(float(s.replace(",", "")), 6)
        known_s = numbers(json.dumps(inp, ensure_ascii=False))
        known = {val(n) for n in known_s} | set(range(0, 101)) | {2026.0, 2027.0, 2569.0, 2570.0}  # CE and Thai BE years
        raw = json.dumps(inp, ensure_ascii=False)
        # gaps are allowed only between interest-rate / percentage figures (e.g. Fed 4.00% minus BOT 1.00%)
        pcts = set()
        for a, b in re.findall(r"(\d+(?:\.\d+)?)(?:\s*[–-]\s*(\d+(?:\.\d+)?))?\s*%", raw):
            pcts.add(round(float(a), 6))
            if b:
                pcts.add(round(float(b), 6))
        small = sorted(pcts)[:300]
        derived = set()
        for k in known:
            derived |= {round(k * 10, 6), round(k / 10, 6), round(k * 100, 6), round(k / 100, 6)}
        for i, a in enumerate(small):
            for b in small[i + 1:]:
                derived.add(round(abs(a - b), 6))
        prose = json.dumps({k: v for k, v in draft.items() if k not in ("cover", "scenario_levels", "review_date")}, ensure_ascii=False)
        unverified = sorted({n for n in numbers(prose) if val(n) not in known and val(n) not in derived})
        if unverified:
            problems.append("numbers not found in input data (check before merging): " + ", ".join(unverified[:30]))
        lv = draft.get("scenario_levels") or {}
        spot = (inp["fx"].get("CNYTHB") or {}).get("last_close")
        try:
            levels = [lv["bear"], *lv["base"], lv["bull"]]
            if spot and not all(abs(x / spot - 1) < 0.10 for x in levels):
                problems.append(f"scenario_levels {levels} are more than 10% from spot {spot}")
            if not (lv["bear"] <= lv["base"][0] <= lv["base"][1] <= lv["bull"]):
                problems.append("scenario_levels not ordered bear <= base <= bull")
        except Exception:
            problems.append("scenario_levels missing or malformed")
        if not problems:
            break
        print(f"attempt {attempt + 1} failed checks:", problems)
        feedback = "\n\nYour previous draft failed these checks. Write a new draft that fixes them:\n- " + "\n- ".join(problems)

    ok = not problems
    draft.update({"date": today, "status": "auto_published" if ok else "pending_approval",
                  "approved_by": None, "approved_at": None,
                  "published_at": now_bkk().strftime("%Y-%m-%d %H:%M") if ok else None,
                  "drafted_by": f"Gemini ({model}) — AI draft, not reviewed by a person"})
    (DATA / "recommendation.json").write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")

    body = [f"## ร่างคำแนะนำ CNYTHB {today}", "",
            f"**Action:** {draft.get('action', {}).get('th')}", "",
            f"**เปลี่ยนจากฉบับก่อน:** {draft.get('changes_vs_previous', {}).get('th', '-')}", "",
            f"**Cover:** {draft.get('cover')} · **Review:** {draft.get('review_date')}", ""]
    body += ["### ⚠️ สิ่งที่ต้องตรวจก่อนกด Merge", *[f"- {p}" for p in problems], ""] if problems else ["✅ ตรวจอัตโนมัติผ่าน (ตัวเลขทุกตัวพบในข้อมูลต้นทาง)", ""]
    if problems:
        body += ["ร่างนี้ตรวจอัตโนมัติไม่ผ่าน จึงยังไม่ขึ้นเว็บ · กด **Merge** = อนุมัติให้ขึ้นเว็บ · ปิด PR = ไม่ใช้ (เว็บใช้ฉบับเดิม)"]
    (DATA.parent / "pr_body.md").write_text("\n".join(body), encoding="utf-8")
    print("\n".join(body))
    import os
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"publish={'true' if ok else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
