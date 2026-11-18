SELECT
    TO_CHAR(DATE_TRUNC('month', completed_at), 'YYYY-MM') AS month,
    region_code,
    SUM(fare_amount) AS ride_revenue
FROM ride_trips
WHERE trip_status = 'COMPLETED'
  AND completed_at >= :start_date
  AND completed_at < :end_date
GROUP BY DATE_TRUNC('month', completed_at), region_code
ORDER BY month, region_code
