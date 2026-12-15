import os
import random
import sqlite3
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 1. Verified X12 CARC/RARC Pairings (Grounded in QuickIntell X12 Reference)
VALID_PAIRINGS = {
    ("CO", "45"): [""],                     # Contractual adjustment
    # Missing info: rendering NPI, diagnosis, referring NPI
    ("CO", "16"): ["N290", "M76", "N286"],
    ("CO", "97"): ["M80", "N19"],           # Bundled / same-session service
    ("CO", "197"): ["M62", "N54"],          # Missing/inconsistent prior auth
    ("CO", "50"): ["N115", "N386"],         # Medical necessity (LCD / NCD)
    ("CO", "29"): [""],                     # Timely filing expired
    ("PR", "1"): [""],                      # Patient deductible
    ("PR", "2"): [""],                      # Patient coinsurance
    # Prior payer adjudicated / missing primary EOB
    ("OA", "23"): ["N479", "N4"],
}

random.seed(42)
payers = ["Aetna", "UnitedHealthcare", "BlueCross", "Cigna", "Medicare"]
valid_keys = list(VALID_PAIRINGS.keys())

rows = []
for i in range(1, 501):
    claim_id = f"CLM-{1000 + (i % 420)}"
    payer = random.choice(payers)
    billed = round(random.uniform(150.0, 1200.0), 2)
    grp, carc = random.choice(valid_keys)
    rarc = random.choice(VALID_PAIRINGS[(grp, carc)])
    paid = round(billed * 0.65, 2) if carc == "45" else (round(billed *
                                                               0.80, 2) if (grp == "PR" and carc == "2") else 0.00)
    remit_date = f"2026-{random.randint(1, 11):02d}-{random.randint(1, 28):02d}"

    # Inject intentional AI hallucinations & front-end rejections for the audit engine to catch
    if i % 20 == 0:
        paid = billed + 50.00                   # Math error: Paid exceeds billed
    elif i % 25 == 0:
        # AI Hallucination: M80 belongs with 97/18/231, not 16
        grp, carc, rarc = "CO", "16", "M80"
        paid = 0.00
    elif i % 30 == 0:
        # Unprocessable claim: should not be in clean 835
        grp, carc, rarc = "CO", "16", "MA130"
        paid = 0.00
    elif i % 35 == 0:
        # AI Hallucination: N479 (COB EOB) belongs with 22/23, not 16
        grp, carc, rarc = "CO", "16", "N479"
        paid = 0.00

    rows.append([claim_id, payer, remit_date, billed, paid, grp, carc, rarc])

df_raw = pd.DataFrame(rows, columns=[
    "claim_id", "payer_name", "remit_date", "billed_amount",
    "paid_amount", "adj_group", "carc", "rarc"
])
df_raw.to_csv(os.path.join(BASE_DIR, "raw_835_remits.csv"), index=False)

# 2. AI Output Audit & ETL Quarantine Gatekeeper
df = df_raw.copy()
df["carc"] = df["carc"].fillna("").astype(str).str.strip()
df["rarc"] = df["rarc"].fillna("").astype(str).str.strip()


def audit_remit_row(row):
    if row["paid_amount"] > row["billed_amount"]:
        return "MATH_ERROR_PAID_EXCEEDS_BILLED"
    if row["rarc"] == "MA130":
        return "UNPROCESSABLE_CLAIM_MA130"
    allowed_rarcs = VALID_PAIRINGS.get((row["adj_group"], row["carc"]), [])
    if row["rarc"] not in allowed_rarcs:
        return f"INVALID_CARC_RARC_PAIR_{row['adj_group']}-{row['carc']}_WITH_{row['rarc']}"
    return ""


df["audit_flag"] = df.apply(audit_remit_row, axis=1)

df_quarantine = df[df["audit_flag"] != ""].copy()
df_clean = df[df["audit_flag"] == ""].drop(columns=["audit_flag"]).copy()

df_quarantine.to_csv(os.path.join(
    BASE_DIR, "quarantine_audit_log.csv"), index=False)
df_clean.to_csv(os.path.join(BASE_DIR, "clean_835_remits.csv"), index=False)

# 3. Load into SQLite & Run SQL Triage
conn = sqlite3.connect(":memory:")
df_clean.to_sql("clean_remits", conn, index=False)

sql_path = os.path.join(BASE_DIR, "rebill_triage.sql")
with open(sql_path, "r") as f:
    triage_df = pd.read_sql_query(f.read(), conn)

triage_df.to_csv(os.path.join(
    BASE_DIR, "rebill_workqueue_summary.csv"), index=False)
print(
    f"Audit Complete! Verified Clean Rows: {len(df_clean)} | Quarantined Discrepancies: {len(df_quarantine)}")
