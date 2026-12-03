-- Issue #76: synthetic demo orders, refunds and equal Linear attribution.
-- October orders are not modified. Refund dates are NOT the Sales reporting period.
BEGIN;

INSERT INTO orders (order_id, order_date, order_status, gross_amount, discount_amount) VALUES
    ('c76_aug_fb', '2026-08-04', 'completed', 650000000, 50000000),
    ('c76_aug_shared', '2026-08-06', 'completed', 400000000, 0),
    ('c76_aug_gg', '2026-08-09', 'completed', 700000000, 50000000),
    ('c76_aug_organic', '2026-08-12', 'completed', 100000000, 0),
    ('c76_aug_cancelled', '2026-08-14', 'cancelled', 900000000, 0),
    ('c76_sep_fb', '2026-09-03', 'completed', 900000000, 50000000),
    ('c76_sep_shared', '2026-09-04', 'completed', 600000000, 0),
    ('c76_sep_gg', '2026-09-06', 'completed', 850000000, 50000000),
    ('c76_sep_tt', '2026-09-07', 'completed', 500000000, 0),
    ('c76_sep_organic', '2026-09-09', 'completed', 120000000, 0),
    ('c76_nov_fb', '2026-11-03', 'completed', 1100000000, 100000000),
    ('c76_nov_shared', '2026-11-04', 'completed', 800000000, 0),
    ('c76_nov_gg', '2026-11-06', 'completed', 1000000000, 50000000),
    ('c76_nov_tt', '2026-11-07', 'completed', 900000000, 50000000),
    ('c76_nov_organic', '2026-11-09', 'completed', 180000000, 0),
    ('c76_nov_cancelled', '2026-11-10', 'cancelled', 1000000000, 0)
ON CONFLICT (order_id) DO NOTHING;

INSERT INTO refunds (refund_id, order_id, refunded_at, refund_amount) VALUES
    ('c76_aug_fb_rf', 'c76_aug_fb', '2026-08-20', 50000000),
    ('c76_aug_shared_rf1', 'c76_aug_shared', '2026-08-10', 40000000),
    ('c76_aug_shared_rf2', 'c76_aug_shared', '2026-08-20', 60000000),
    -- Outside the 30-day window: excluded even when observed by as_of_date.
    ('c76_aug_shared_late', 'c76_aug_shared', '2026-09-10', 90000000),
    ('c76_sep_fb_rf', 'c76_sep_fb', '2026-09-18', 50000000),
    ('c76_sep_shared_rf', 'c76_sep_shared', '2026-09-20', 100000000),
    ('c76_sep_tt_rf', 'c76_sep_tt', '2026-09-25', 50000000),
    ('c76_nov_fb_rf1', 'c76_nov_fb', '2026-11-18', 100000000),
    ('c76_nov_fb_rf2', 'c76_nov_fb', '2026-11-25', 50000000),
    ('c76_nov_shared_rf', 'c76_nov_shared', '2026-11-15', 200000000),
    ('c76_nov_gg_rf', 'c76_nov_gg', '2026-11-21', 50000000),
    ('c76_nov_tt_rf', 'c76_nov_tt', '2026-11-20', 100000000),
    -- Inside 30 days, but NOT observed in the catalog snapshot as_of_date=2026-12-05.
    ('c76_nov_tt_future', 'c76_nov_tt', '2026-12-06', 25000000)
ON CONFLICT (refund_id) DO NOTHING;

INSERT INTO order_attribution (order_id, campaign_id, credit_weight) VALUES
    ('c76_aug_fb', 'fb_ret', 1),
    ('c76_aug_shared', 'fb_ret', 0.5), ('c76_aug_shared', 'gg_brand', 0.5),
    ('c76_aug_gg', 'gg_brand', 1),
    ('c76_aug_organic', 'email_organic', 1),
    ('c76_aug_cancelled', 'fb_ret', 1),
    ('c76_sep_fb', 'fb_ret', 1),
    ('c76_sep_shared', 'fb_ret', 0.5), ('c76_sep_shared', 'gg_brand', 0.5),
    ('c76_sep_gg', 'gg_brand', 1),
    ('c76_sep_tt', 'tt_awareness', 1),
    ('c76_sep_organic', 'email_organic', 1),
    ('c76_nov_fb', 'fb_ret', 1),
    ('c76_nov_shared', 'fb_ret', 0.5), ('c76_nov_shared', 'gg_brand', 0.5),
    ('c76_nov_gg', 'gg_brand', 1),
    ('c76_nov_tt', 'tt_awareness', 1),
    ('c76_nov_organic', 'email_organic', 1),
    ('c76_nov_cancelled', 'fb_ret', 1)
ON CONFLICT (order_id, campaign_id) DO NOTHING;

COMMIT;
