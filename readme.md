Healthcare 835 Remit Audit & Denial Triage Pipeline

A backend Python and SQL project built to catch AI-generated data errors in healthcare remittance files (EDI 835) and sort valid denials into actionable billing queues—no dashboards required.

Why I Built This

Because of HIPAA, it is tough to find real-world healthcare remittance datasets. If I created the data myself, I would know what validation errors I created. I used both Gemini and Claude to generate sample 835 dataset but I noticed it kept creating illogical code combinations: pairing a same-session bundling remark (M15) with a single service, supplemental code (M80) not paired with correct CARC but instead with CO16, and mixing unprocessable front-end rejections (MA130) into clean payment records.

In real medical billing, letting bad data slip through causes wasted time appealing unprocessable claims or double-counting resubmissions. I built this pipeline to act as a proof-of-conept logic gatekeeper: validate the raw file against real X12 CARC/RARC rules first, quarantine the broken rows, and use SQL to prioritize the claims that actually need to be rebilled.

How It Works

1. Data Validation & Quarantine (build_and_clean.py)
Using Python (pandas), the script checks incoming remittance rows against a lookup dictionary of valid X12 CARC/RARC pairings and basic math rules. Anything that doesn't make sense gets kicked out to quarantine_audit_log.csv with a clear reason tag before it ever touches the clean database:

•	Illogical CARC/RARC Pairings: Flags combinations that violate X12 rules (for example, CO-16 paired with M80 or N479).
•	Unprocessable Claims (MA130): Pulls MA130 rows out of the clean remit table since unprocessable claims don't have appeal rights and need to be fixed on the front end.
•	Math Errors: Catches rows where the paid amount is higher than the billed amount.

2. SQL Denial Triage (rebill_triage.sql)

Once the clean records are loaded into SQLite, a SQL script uses Common Table Expressions (CTEs) and PARTITION BY window functions to organize the work:

•	Removes Duplicate Resubmissions: Uses ROW_NUMBER() OVER (PARTITION BY claim_id...) to grab only the latest remittance status for each claim.
•	Routes Claims by Action: Uses CASE logic to separate administrative fixes—like CO-16 (missing info) or CO-197 + M62 (missing auth number)—from clinical appeals (CO-50, CO-197 + N54), patient balances (PR), and contractual write-offs (CO-45, CO-97).
•	Calculates Payer Breakdown: Uses SUM() OVER (PARTITION BY payer_name) to show what percentage of each payer's unpaid balance sits in each workqueue.

Project Status & Next Steps (Work in Progress)

•	Phase 1 (Complete): Core Python ETL pipeline, initial X12 validation rules, quarantine logging, and SQL window-function triage queries.
•	Phase 2 (In Progress): Ongoing quality-assurance audit of clean_835_remits.csv to catch additional subtle CARC/RARC edge cases and expand the X12 reference lookup table so zero invalid combinations pass through.

Files in This Repo

•	build_and_clean.py — Generates the test dataset (with intentional AI errors mixed in), runs the audit rules, and executes the SQL triage query.
•	rebill_triage.sql — The SQL script handling deduplication, queue routing, and payer percentage calculations.
•	raw_835_remits.csv — The raw, unaudited input file.
•	quarantine_audit_log.csv — Every flagged row that failed validation, along with the reason why.
•	clean_835_remits.csv — The verified records cleared for triage.
•	rebill_workqueue_summary.csv — The final prioritized summary by payer and action queue.

