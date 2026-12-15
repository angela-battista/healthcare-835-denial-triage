-- Step 1: Deduplicate resubmitted claims to get only the latest remittance status
WITH latest_remits AS (
    SELECT
        claim_id,
        payer_name,
        remit_date,
        billed_amount,
        paid_amount,
        adj_group,
        carc,
        rarc,
        ROW_NUMBER() OVER (
            PARTITION BY claim_id 
            ORDER BY remit_date DESC
        ) AS remit_rank
    FROM clean_remits
),

-- Step 2: Apply RCM business rules to route claims into actionable queues
triage_routing AS (
    SELECT
        claim_id,
        payer_name,
        billed_amount,
        paid_amount,
        (billed_amount - paid_amount) AS unpaid_balance,
        adj_group || '-' || carc AS reason_code,
        rarc,
        CASE
            WHEN adj_group = 'CO' AND carc = '16' THEN 'REBILL_MISSING_INFO'
            WHEN adj_group = 'OA' AND carc = '23' THEN 'REBILL_SECONDARY_PAYER'
            WHEN adj_group = 'CO' AND carc IN ('197', '29', '50') THEN 'APPEAL_CANDIDATE'
            WHEN adj_group = 'PR' THEN 'PATIENT_RESPONSIBILITY'
            WHEN adj_group = 'CO' AND carc = '45' THEN 'CONTRACTUAL_WRITEOFF'
            ELSE 'MANUAL_REVIEW'
        END AS workqueue_bucket
    FROM latest_remits
    WHERE remit_rank = 1
),

-- Step 3: Aggregate totals by payer and queue
queue_totals AS (
    SELECT
        payer_name,
        workqueue_bucket,
        COUNT(claim_id) AS claim_count,
        ROUND(SUM(unpaid_balance), 2) AS total_unpaid_amount
    FROM triage_routing
    GROUP BY payer_name, workqueue_bucket
)

-- Final Output: Calculate % of each payer's unpaid balance per action bucket using PARTITION BY
SELECT
    payer_name,
    workqueue_bucket,
    claim_count,
    total_unpaid_amount,
    ROUND(
        100.0 * total_unpaid_amount / SUM(total_unpaid_amount) OVER (PARTITION BY payer_name),
        1
    ) AS pct_of_payer_unpaid
FROM queue_totals
ORDER BY payer_name, total_unpaid_amount DESC;
