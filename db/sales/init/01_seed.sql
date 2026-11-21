INSERT INTO orders VALUES
    ('o1', '2026-10-04', 'completed', 900000000, 50000000),
    ('o2', '2026-10-09', 'completed', 1000000000, 0),
    ('o3', '2026-10-11', 'completed', 700000000, 60000000),
    ('o4', '2026-10-13', 'completed', 650000000, 30000000),
    ('o5', '2026-10-14', 'cancelled', 900000000, 0),
    ('o6', '2026-10-15', 'completed', 150000000, 0),
    ('o8', '2026-10-16', 'completed', 200000000, 0);
INSERT INTO refunds VALUES
    ('rf2', 'o2', '2026-10-20', 100000000),
    ('rf4a', 'o4', '2026-10-22', 40000000),
    ('rf4b', 'o4', '2026-10-28', 60000000),
    ('rf4late', 'o4', '2026-11-20', 50000000);
INSERT INTO order_attribution VALUES
    ('o1', 'fb_ret', 1),
    ('o2', 'fb_ret', 0.5), ('o2', 'gg_brand', 0.5),
    ('o3', 'gg_brand', 1),
    ('o4', 'tt_awareness', 1),
    ('o5', 'tt_awareness', 1),
    ('o6', 'email_organic', 1),
    ('o8', 'fb_ret', 0.5), ('o8', 'gg_brand', 0.5);
