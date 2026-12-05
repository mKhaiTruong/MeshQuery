SELECT
    to_char(o.order_date, 'YYYY-MM') AS period,
    MIN(o.order_date) AS first_date,
    MAX(o.order_date) AS last_date,
    COUNT(DISTINCT o.order_id) AS source_row_count,
    COUNT(DISTINCT a.campaign_id) AS campaign_count
FROM orders AS o
JOIN order_attribution AS a ON a.order_id = o.order_id
WHERE o.order_status = 'completed'
GROUP BY 1
ORDER BY 1
