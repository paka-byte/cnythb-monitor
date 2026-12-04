"""Send the 08:30 daily summary through Brevo to two contact lists (Thai and Chinese).

Subscribers sign up via Brevo hosted forms (one per language) linked from the website,
so no e-mail address is ever stored in this public repository.
Brevo inserts the unsubscribe link ({{ unsubscribe }}) required for marketing e-mail.

Uses the recommendation on main (approved, or the initial seed marked as not approved).
If a draft PR is still open, the email says so.

Set DRY_RUN=1 to write the HTML to out/ instead of sending.
"""
import html
import os
from datetime import date, timedelta
from pathlib import Path

from common import ROOT, env, http_json, load, now_bkk

SITE_URL = os.environ.get("SITE_URL", "https://paka-byte.github.io/cnythb-monitor")
BREVO = "https://api.brevo.com/v3"


def is_business_day(d: date) -> bool:
    hol = {h["date"] for h in (load("th_holidays.json", {}) or {}).get("holidays", [])}
    return d.weekday() < 5 and d.isoformat() not in hol


def last_approved():
    """main only ever holds an approved (or the initial unapproved seed) recommendation;
    drafts live on PR branches. PENDING=1 is set by the workflow when a draft PR is open."""
    return load("recommendation.json"), os.environ.get("PENDING") == "1"


def pct(s, n=None, days=None):
    """% change vs n observations ago, or vs the last close on/before `days` calendar days ago."""
    last = s[-1][1]
    if days is not None:
        cut = (date.fromisoformat(s[-1][0]) - timedelta(days=days)).isoformat()
        prior = [v for d, v in s if d <= cut]
        a = prior[-1] if prior else s[0][1]
    else:
        a = s[max(0, len(s) - 1 - n)][1]
    return (last / a - 1) * 100


def render(lang, rec, pending):
    th = lang == "th"
    fx = load("fx.json") or load("fx_seed.json")
    s = fx["CNYTHB"]
    last, d = s[-1][1], s[-1][0]
    c1, c1m, c1y = pct(s, 1), pct(s, days=30), pct(s, days=365)
    arrow = "▲" if c1 > 0 else "▼" if c1 < 0 else "■"
    verb = rec["verb"][lang]
    today = now_bkk().date()
    events = [e for e in load("calendar.json")["events"] if e.get("iso") and e["impact"] == "HIGH"
              and 0 <= (date.fromisoformat(e["iso"]) - today).days <= 7]
    e = html.escape
    col = lambda v: "#d93848" if v > 0 else "#1f9d63"  # up = more expensive for a CNY buyer
    subject = (f"CNYTHB {last:.4f} {arrow}{abs(c1):.2f}% · {verb} · {today:%d/%m}" if th
               else f"CNYTHB {last:.4f} {arrow}{abs(c1):.2f}% · {verb} · {today:%m/%d}")
    appr = (f"อนุมัติโดย {e(rec.get('approved_by') or '-')} · {e(rec.get('approved_at') or '-')}" if th
            else f"审批人 {e(rec.get('approved_by') or '-')} · {e(rec.get('approved_at') or '-')}")
    if rec.get("status") == "auto_published":
        appr = (f"อัปเดต {e(rec.get('published_at') or '-')}" if th else f"更新于 {e(rec.get('published_at') or '-')}")
    elif rec.get("status") != "approved":
        appr = "ยังไม่มีฉบับที่ผ่านการอนุมัติ" if th else "尚无已审批版本"
    pend = (("<p style='background:#fff4dc;padding:8px 10px;border-radius:6px;font-size:13px'>ร่างวันนี้ตรวจอัตโนมัติไม่ผ่าน จึงยังแสดงคำแนะนำฉบับก่อนหน้า</p>" if th
             else "<p style='background:#fff4dc;padding:8px 10px;border-radius:6px;font-size:13px'>今日草稿未通过自动检查,仍显示上一版建议</p>") if pending else "")
    li = lambda xs: "".join(f"<li style='margin:4px 0'>{e(x)}</li>" for x in xs)
    ev = "".join(f"<li>{e(x['date'])} — {e(x['event'])}</li>" for x in events) or ("<li>ไม่มี</li>" if th else "<li>无</li>")
    L = {"rate": "บาทต่อ 1 หยวน" if th else "泰铢 / 1人民币", "d1": "1 วัน" if th else "1日", "m1": "1 เดือน" if th else "1个月",
         "y1": "1 ปี" if th else "1年", "why": "ทำไม" if th else "原因", "chg": "อะไรจะทำให้เปลี่ยนใจ" if th else "什么会改变决定",
         "ev": "เหตุการณ์สำคัญ 7 วันข้างหน้า" if th else "未来7天重要事件", "btn": "ดู Dashboard" if th else "查看仪表盘",
         "foot": ("เครื่องมือช่วยตัดสินใจ ไม่ใช่คำแนะนำการลงทุน · ไม่มีตัวเลขของบริษัทในอีเมลนี้ · ราคาปิด " if th
                  else "决策辅助工具,非投资建议 · 本邮件不含公司数据 · 收盘日期 "),
         "unsub": "ยกเลิกรับอีเมล" if th else "退订"}
    body = f"""<!DOCTYPE html><html><body style="margin:0;background:#eef2f7;font-family:Arial,'Noto Sans Thai','Noto Sans SC',sans-serif;color:#13233a">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:16px">
<table role="presentation" width="100%" style="max-width:560px;background:#ffffff;border-radius:10px" cellpadding="0" cellspacing="0">
<tr><td style="background:#0a1424;color:#fff;padding:14px 18px;border-radius:10px 10px 0 0;font-weight:bold">CNYTHB Monitor · {today:%d %b %Y}</td></tr>
<tr><td style="padding:18px">
{pend}
<p style="margin:0;font-size:12px;color:#5b6b80">{e(rec['date'])} · {appr}</p>
<p style="margin:6px 0 4px;font-size:24px;font-weight:bold;color:#b86e00">{e(verb)}</p>
<p style="margin:0 0 14px;font-size:14px">{e(rec['action'][lang])}</p>
<table role="presentation" width="100%" cellpadding="8" cellspacing="0" style="background:#f4f7fb;border-radius:8px;font-size:14px">
<tr><td><b style="font-size:22px">{last:.4f}</b><br><span style="color:#5b6b80;font-size:12px">{L['rate']}</span></td>
<td align="right">{L['d1']} <b style="color:{col(c1)}">{c1:+.2f}%</b><br>{L['m1']} <b style="color:{col(c1m)}">{c1m:+.2f}%</b><br>{L['y1']} <b style="color:{col(c1y)}">{c1y:+.2f}%</b></td></tr></table>
<p style="margin:16px 0 4px;font-weight:bold">{L['why']}</p><ul style="margin:0;padding-left:18px;font-size:14px">{li(rec['plain_why'][lang])}</ul>
<p style="margin:14px 0 4px;font-weight:bold">{L['chg']}</p><ul style="margin:0;padding-left:18px;font-size:14px">{li((rec.get('plain_triggers') or rec['plain_change'])[lang])}</ul>
<p style="margin:14px 0 4px;font-weight:bold">{L['ev']}</p><ul style="margin:0;padding-left:18px;font-size:14px">{ev}</ul>
<p style="margin:14px 0;font-size:14px;background:#fff4dc;padding:10px;border-radius:6px">{rec['plain_when'][lang]}</p>
<p style="text-align:center;margin:18px 0 6px"><a href="{SITE_URL}" style="background:#1f6fd1;color:#fff;text-decoration:none;padding:12px 22px;border-radius:6px;font-weight:bold;display:inline-block">{L['btn']}</a></p>
</td></tr>
<tr><td style="padding:12px 18px;font-size:11px;color:#6b7a8f;border-top:1px solid #e3e8ef">{L['foot']}{d} · Alpha Vantage / FRED<br><a href="{{{{ unsubscribe }}}}" style="color:#6b7a8f">{L['unsub']}</a></td></tr>
</table></td></tr></table></body></html>"""
    return subject, body


def main():
    today = now_bkk().date()
    if not is_business_day(today) and not os.environ.get("FORCE_SEND"):
        print("Not a business day — skip")
        return
    rec, pending = last_approved()
    dry = os.environ.get("DRY_RUN")
    for lang, list_var in (("th", "BREVO_LIST_TH"), ("zh", "BREVO_LIST_ZH")):
        subject, body = render(lang, rec, pending)
        if dry:
            out = ROOT / "out"
            out.mkdir(exist_ok=True)
            (out / f"email_{lang}.html").write_text(body, encoding="utf-8")
            print("DRY", lang, subject)
            continue
        key = env("BREVO_KEY")
        list_id = os.environ.get(list_var, "").strip()
        if not list_id:
            print(f"{list_var} not set — skip {lang}")
            continue
        hdr = {"api-key": key}
        camp = http_json(f"{BREVO}/emailCampaigns", headers=hdr, method="POST", body={
            "name": f"CNYTHB {lang} {today.isoformat()}", "subject": subject, "htmlContent": body,
            "sender": {"name": env("MAIL_FROM_NAME", required=False) or "CNYTHB Monitor", "email": env("MAIL_FROM")},
            "recipients": {"listIds": [int(list_id)]}})
        http_json(f"{BREVO}/emailCampaigns/{camp['id']}/sendNow", headers=hdr, method="POST", body={})
        print("sent", lang, camp["id"], subject)


if __name__ == "__main__":
    main()
