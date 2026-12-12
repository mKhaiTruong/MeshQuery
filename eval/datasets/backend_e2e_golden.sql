-- Independent cross-check for the first day with refunds in a non-cancelled
-- order (2026-08-08). Outputs are compared to the Python fixture oracle in tests.
-- marketing
SELECT c.campaign_id, SUM(d.spend) AS ad_spend, SUM(d.attributed_revenue) AS attributed_revenue
FROM campaigns c
JOIN ad_spend d USING (campaign_id)
WHERE d.spend_date = DATE '2026-08-08'
GROUP BY c.campaign_id
ORDER BY c.campaign_id;
-- sales
SELECT a.campaign_id, SUM(n.net * a.credit_weight) AS reconciled_revenue
FROM (
    SELECT o.order_id, o.gross_amount - o.discount_amount - COALESCE((
        SELECT SUM(r.refund_amount)
        FROM refunds r
        WHERE r.order_id = o.order_id
          AND r.refunded_at - o.order_date BETWEEN 0 AND 29
          AND r.refunded_at <= DATE '2026-12-05'
    ), 0) AS net
    FROM orders o
    WHERE o.order_date = DATE '2026-08-08' AND o.order_status = 'completed'
) AS n
JOIN order_attribution a USING (order_id)
GROUP BY a.campaign_id
ORDER BY a.campaign_id;
