SELECT
    CASE WHEN :grain = 'week'
        THEN to_char(s.spend_date, 'IYYY-"W"IW')
        ELSE to_char(s.spend_date, 'YYYY-MM') END AS period,
    s.campaign_id,
    c.campaign_name,
    c.channel,
    SUM(s.spend) AS ad_spend,
    SUM(s.attributed_revenue) AS attributed_revenue
FROM ad_spend AS s
JOIN campaigns AS c ON c.campaign_id = s.campaign_id
WHERE s.spend_date >= :period_start AND s.spend_date < :period_end
  AND (CAST(:channels AS text[]) IS NULL OR c.channel = ANY(CAST(:channels AS text[])))
  AND (CAST(:exclude_channels AS text[]) IS NULL OR c.channel <> ALL(CAST(:exclude_channels AS text[])))
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2
