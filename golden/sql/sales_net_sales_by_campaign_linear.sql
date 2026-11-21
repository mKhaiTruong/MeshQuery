SELECT
    CASE WHEN :grain = 'week'
        THEN to_char(o.order_date, 'IYYY-"W"IW')
        ELSE to_char(o.order_date, 'YYYY-MM') END AS period,
    a.campaign_id,
    SUM((o.gross_amount - o.discount_amount - COALESCE(r.refund_30d, 0)) * a.credit_weight) AS reconciled_revenue
FROM orders AS o
JOIN order_attribution AS a ON a.order_id = o.order_id
LEFT JOIN (
    SELECT rf.order_id, SUM(rf.refund_amount) AS refund_30d
    FROM refunds AS rf
    JOIN orders AS original_order ON original_order.order_id = rf.order_id
    WHERE rf.refunded_at >= original_order.order_date
      AND rf.refunded_at < original_order.order_date + INTERVAL '30 days'
      AND rf.refunded_at <= :as_of_date
    GROUP BY rf.order_id
) AS r ON r.order_id = o.order_id
WHERE o.order_status = 'completed'
  AND o.order_date >= :period_start AND o.order_date < :period_end
GROUP BY 1, 2
ORDER BY 1, 2
