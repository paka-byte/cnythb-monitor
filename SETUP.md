# CNYTHB Monitor — คู่มือตั้งค่า

เว็บ: `https://cnythb-monitor.netlify.app` · repo: `paka-byte/cnythb-monitor` (Public)

## ระบบทำงานอย่างไร

| เวลา (ไทย) | งาน | ต้องมีคนกดไหม |
|---|---|---|
| 07:00 จ.–ศ. | ดึงราคา FX (Alpha Vantage) + ตัวเลขสหรัฐฯ (FRED) → อัปเดตเว็บ | ไม่ต้อง |
| 07:00 จ.–ศ. | Gemini ร่างคำแนะนำ → ตรวจอัตโนมัติ → **ผ่าน = ขึ้นเว็บเลย** (ติดป้าย "ร่างโดย AI · ยังไม่มีคนตรวจ") | ไม่ต้อง |
| 07:00 จ.–ศ. | **ตรวจไม่ผ่าน** = ไม่ขึ้นเว็บ ใช้ฉบับเดิม + เปิด PR "⚠️ ร่างคำแนะนำตรวจไม่ผ่าน" | ถ้าอยากใช้ร่างนั้น กด Merge |
| 08:30 จ.–ศ. | ส่งอีเมลสรุป (ไทย/จีน) ผ่าน Brevo ใช้ฉบับล่าสุดบน main | ไม่ต้อง |

ตัวเลขบริษัท (ยอดจ่ายรายเดือน, forward) กรอกในหน้าเว็บและ**เก็บในเบราว์เซอร์ของแต่ละคนเท่านั้น** ไม่ขึ้น GitHub ไม่ส่งให้ Gemini ไม่อยู่ในอีเมล

## ขั้นที่ 1 — สร้าง repo
GitHub → New repository → ชื่อ `cnythb-monitor` → Public → **ไม่ต้องติ๊ก** README / .gitignore → Create
(แล้วบอก Claude ให้ push โค้ด หรืออัปโหลดไฟล์ในโฟลเดอร์นี้เอง)

## ขั้นที่ 2 — Secrets (ห้ามใส่ในโค้ดหรือแชท)
repo → Settings → Secrets and variables → Actions → **Secrets** → New repository secret

| ชื่อ | ได้จาก |
|---|---|
| `ALPHAVANTAGE_KEY` | alphavantage.co → Get free API key |
| `FRED_KEY` | fred.stlouisfed.org → My Account → API Keys |
| `GEMINI_KEY` | aistudio.google.com → Get API key |
| `BREVO_KEY` | Brevo → SMTP & API → API Keys |

> `BOT_KEY` (แบงก์ชาติ) ยังไม่ใช้ในเวอร์ชันนี้ — เฟสถัดไปจะต่อ BOT API แทนการกรอกตัวเลขไทยมือ

## ขั้นที่ 3 — Variables (ค่าที่เปิดเผยได้)
Settings → Secrets and variables → Actions → **Variables**

| ชื่อ | ตัวอย่าง |
|---|---|
| `SITE_URL` | `https://cnythb-monitor.netlify.app` |
| `MAIL_FROM` | อีเมลผู้ส่งที่ยืนยันใน Brevo แล้ว |
| `MAIL_FROM_NAME` | `CNYTHB Monitor` |
| `BREVO_LIST_TH` | เลข list ภาษาไทย เช่น `3` |
| `BREVO_LIST_ZH` | เลข list ภาษาจีน เช่น `4` |
| `BREVO_FORM_TH` | ลิงก์ฟอร์มสมัคร (ไทย) |
| `BREVO_FORM_ZH` | ลิงก์ฟอร์มสมัคร (จีน) |
| `GEMINI_MODEL` | (ไม่ต้องใส่ก็ได้) ค่าเริ่มต้น `gemini-2.5-flash` |

## ขั้นที่ 4 — Brevo
1. สมัคร brevo.com (ฟรี) → **Senders, Domains** → เพิ่มและยืนยันอีเมลผู้ส่ง
2. **Contacts → Lists** → สร้าง 2 list: `CNYTHB TH` และ `CNYTHB ZH` → จดเลข ID
3. **Contacts → Forms** → สร้างฟอร์มสมัคร 2 อัน (ไทย → list TH, จีน → list ZH) เปิด **double opt-in** → คัดลอกลิงก์ฟอร์ม (Share link) ไปใส่ `BREVO_FORM_TH` / `BREVO_FORM_ZH`
4. ปุ่ม "สมัครรับอีเมล" จะขึ้นในหน้าผู้บริหารเองหลังรอบอัปเดตถัดไป

## ขั้นที่ 5 — Netlify
Add new site → Import from GitHub → เลือก `cnythb-monitor` → ระบบอ่าน `netlify.toml` เอง (publish = `site`) → Site settings → เปลี่ยนชื่อเป็น `cnythb-monitor`

## ขั้นที่ 6 — Label + ทดสอบ
1. Issues → Labels → New label ชื่อ `recommendation`
2. Actions → **daily-update** → Run workflow → ควรมี commit ข้อมูล + PR ร่างคำแนะนำ
3. Actions → **daily-email** → Run workflow (dry_run = true) → ดาวน์โหลด `email-preview` ดูหน้าตาอีเมล
4. พร้อมแล้ว รัน daily-email อีกครั้งโดยปิด dry_run เพื่อส่งจริง

## งานดูแลประจำ
- **ปีละครั้ง:** ใส่วันหยุดสถาบันการเงินใน `data/th_holidays.json` (ระบบข้ามเสาร์-อาทิตย์อยู่แล้ว)
- **เดือนละครั้ง (~10 นาที):** อัปเดต `data/research_notes.json` (ตัวเลขจีน/ไทยที่ตรวจแล้ว) และ `data/calendar.json` — Gemini ใช้ข้อมูลนี้ประกอบการร่าง
- **เมื่อมี PR "⚠️":** แปลว่าร่างวันนั้นตรวจไม่ผ่าน — เว็บยังใช้ฉบับเดิม อ่านเหตุผลใน PR แล้วเลือก Merge หรือปิด
- **อยากกลับไปใช้แบบต้องมีคนอนุมัติทุกวัน:** แก้ `daily.yml` ลบขั้น "Auto-publish" ออก และให้ขั้น PR ทำงานทุกครั้ง

## ข้อจำกัดที่ควรรู้
- Alpha Vantage ฟรี 25 ครั้ง/วัน (ระบบใช้ 4) — ถ้าดึงไม่ได้ เว็บแสดงราคาปิดล่าสุดที่มีจริง ไม่สร้างตัวเลขเอง
- ดัชนีดอลลาร์ใช้ Fed Broad Index (FRED `DTWEXBGS`) แทน DXY ซึ่งเป็นข้อมูลลิขสิทธิ์
- ส่วนข้อมูลจีน/ไทย ธนาคารกลาง และข่าว ในหน้า Treasury ยังเป็นข้อมูลวิจัย ณ วันที่ระบุ จนกว่าจะอัปเดต (เฟสถัดไป: ให้ Gemini อ่านหน้าประกาศ NBS/BOT แล้วเปิด PR ให้ตรวจ)
- Gemini ฟรีอาจใช้ข้อมูลที่ส่งไปพัฒนาโมเดล — ระบบส่งเฉพาะข้อมูลสาธารณะ
- การตรวจอัตโนมัติจับได้เฉพาะตัวเลขแต่ง/รูปแบบผิด **จับไม่ได้ถ้า AI ตีความผิด** (เช่น สรุปทิศทางผิดจากข้อมูลจริง) — ควรมีคนเปิดอ่านอย่างน้อยสัปดาห์ละครั้ง
- เป็นเครื่องมือช่วยตัดสินใจ ไม่ใช่คำแนะนำการลงทุน และไม่ส่งคำสั่งซื้อขาย

## โครงไฟล์
```
data/        fx.json live.json recommendation.json calendar.json research_notes.json th_holidays.json status.json
scripts/     fetch_fx.py fetch_fred.py build.py draft_recommendation.py stamp_approval.py send_email.py
templates/   dashboard.html   (หน้าเว็บต้นแบบ — build.py เติมข้อมูลลงไป)
site/        index.html       (ไฟล์ที่ Netlify เผยแพร่)
.github/workflows/  daily.yml approve.yml email.yml
```

## ข้อมูลที่อัปเดตอัตโนมัติจากหน้าทางการ (fetch_research.py)

ใช้ Gemini ฟรี **แบบไม่ค้นเว็บ** (key ฟรีค้นเว็บไม่ได้ ติดโควตา 429) — สคริปต์ดาวน์โหลดหน้าทางการเอง แล้วให้ Gemini แค่อ่านตัวเลขจากข้อความ

- **จีน (NBS English press releases):** GDP, PMI, CPI, PPI, ยอดค้าปลีก, ผลผลิตอุตสาหกรรม, ราคาบ้านใหม่
- **ปฏิทิน:** ตารางประชุม FOMC (Federal Reserve) และวันออกตัวเลขจ้างงาน NFP (BLS) — อ่านด้วยโค้ดล้วน ไม่ใช้ AI
- ตัวเลขที่ AI อ่านต้องผ่านการตรวจ: เลขอยู่ในหน้านั้นจริง · ประโยคที่อ้างอยู่ในหน้านั้นจริงและมีเลขนั้น · วันที่ใหม่กว่าของเดิม · อยู่ในช่วงสมเหตุสมผล · ไม่ผ่าน = ใช้ค่าเดิม
- **ยังเป็นมือ (ไม่มีหน้าทางการที่อ่านอัตโนมัติได้):** ไทย (GDP/CPI/BOT/ดุลบัญชีเดินสะพัด/การค้า/ท่องเที่ยว), ศุลกากรจีน (ส่งออก/ดุลการค้า), SAFE, PBOC (fixing/RRR/LPR), ราคาตลาดดอกเบี้ย Fed — แก้ที่ `SPECS` ใน `scripts/fetch_research.py` หรือหน้า HTML; ถ้าเก่าเกิน `max_age` เว็บจะติดป้าย STALE
- ข้อจำกัด: ถ้า AI อ่านผิดบรรทัดในหน้าที่มีเลขนั้นจริง ระบบอาจพลาด · คำอธิบายผลต่อ CNYTHB ของแถวที่อัปเดตเองเป็นการตีความของ AI
