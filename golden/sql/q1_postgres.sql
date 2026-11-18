SELECT
    TO_CHAR(DATE_TRUNC('month', completed_at), 'YYYY-MM') AS month,
    region_code,
    COUNT(*) AS completed_trips
FROM ride_trips
WHERE trip_status = 'COMPLETED'
  AND completed_at >= :start_date
  AND completed_at < :end_date
GROUP BY DATE_TRUNC('month', completed_at), region_code
ORDER BY month, region_code
