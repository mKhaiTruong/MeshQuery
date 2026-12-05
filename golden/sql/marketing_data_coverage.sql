SELECT
    to_char(spend_date, 'YYYY-MM') AS period,
    MIN(spend_date) AS first_date,
    MAX(spend_date) AS last_date,
    COUNT(*) AS source_row_count,
    COUNT(DISTINCT campaign_id) AS campaign_count
FROM ad_spend
GROUP BY 1
ORDER BY 1
