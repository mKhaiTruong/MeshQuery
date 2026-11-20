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
WHERE s.spend_date >= :start_date AND s.spend_date < :end_date
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2
