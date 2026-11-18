SELECT
    DATE_FORMAT(sale_date, '%Y-%m') AS month,
    region_code,
    SUM(net_amount) AS car_revenue
FROM car_sales
WHERE sale_status = 'COMPLETED'
  AND sale_date >= :start_date
  AND sale_date < :end_date
GROUP BY DATE_FORMAT(sale_date, '%Y-%m'), region_code
ORDER BY month, region_code
