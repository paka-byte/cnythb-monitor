"""Mark data/recommendation.json as approved by the GitHub user who merged the draft PR."""
from common import env, load, now_bkk, save

rec = load("recommendation.json")
rec["status"] = "approved"
rec["approved_by"] = env("APPROVER")
rec["approved_at"] = now_bkk().strftime("%Y-%m-%d %H:%M")
save("recommendation.json", rec)
print("approved by", rec["approved_by"])
