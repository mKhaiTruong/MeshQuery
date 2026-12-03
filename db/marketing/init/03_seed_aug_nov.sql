-- Issue #76: deterministic synthetic VND data; keep the original October seed unchanged.
-- Safe to apply to an existing demo DB: insert only namespaced, previously absent rows.
BEGIN;

INSERT INTO ad_spend (spend_id, spend_date, campaign_id, spend, attributed_revenue) VALUES
    ('c76_aug_fb', '2026-08-05', 'fb_ret', 200000000, 1000000000),
    ('c76_aug_gg', '2026-08-06', 'gg_brand', 300000000, 900000000),
    ('c76_aug_prospect', '2026-08-07', 'fb_prospect', 50000000, 250000000),
    ('c76_sep_fb', '2026-09-05', 'fb_ret', 250000000, 1250000000),
    ('c76_sep_gg', '2026-09-06', 'gg_brand', 350000000, 1050000000),
    ('c76_sep_tt', '2026-09-07', 'tt_awareness', 150000000, 900000000),
    ('c76_sep_prospect', '2026-09-08', 'fb_prospect', 75000000, 375000000),
    ('c76_nov_fb', '2026-11-05', 'fb_ret', 350000000, 2100000000),
    ('c76_nov_gg', '2026-11-06', 'gg_brand', 450000000, 1575000000),
    ('c76_nov_tt', '2026-11-07', 'tt_awareness', 250000000, 1750000000),
    ('c76_nov_prospect', '2026-11-08', 'fb_prospect', 0, 100000000)
ON CONFLICT (spend_id) DO NOTHING;

COMMIT;
