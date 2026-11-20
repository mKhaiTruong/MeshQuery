SELECT order_id
FROM order_attribution
GROUP BY order_id
HAVING ABS(SUM(credit_weight) - 1) > 0.000001
    OR MAX(credit_weight) - MIN(credit_weight) > 0.000001
ORDER BY order_id
