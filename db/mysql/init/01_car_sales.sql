CREATE TABLE car_sales (
    sale_id VARCHAR(20) PRIMARY KEY,
    sale_date DATETIME NOT NULL,
    region_code VARCHAR(10) NOT NULL,
    sale_status VARCHAR(20) NOT NULL,
    net_amount DECIMAL(15, 2) NOT NULL,
    CONSTRAINT chk_sale_amount CHECK (net_amount >= 0),
    CONSTRAINT chk_sale_region CHECK (region_code IN ('HN', 'HCM')),
    INDEX idx_car_month_region (sale_date, region_code)
);

-- Synthetic data in VND, business timestamps in Asia/Ho_Chi_Minh.
-- CANCELLED rows demonstrate that status filters must be applied.
INSERT INTO car_sales
    (sale_id, sale_date, region_code, sale_status, net_amount)
VALUES
    ('S001', '2026-09-05 10:00:00', 'HN',  'COMPLETED', 500000000.00),
    ('S002', '2026-09-19 14:00:00', 'HN',  'COMPLETED', 600000000.00),
    ('S003', '2026-09-11 09:30:00', 'HCM', 'COMPLETED', 700000000.00),
    ('S004', '2026-09-20 16:00:00', 'HCM', 'CANCELLED', 750000000.00),
    ('S005', '2026-10-03 11:00:00', 'HN',  'COMPLETED', 550000000.00),
    ('S006', '2026-10-18 15:30:00', 'HN',  'CANCELLED', 580000000.00),
    ('S007', '2026-10-07 10:30:00', 'HCM', 'COMPLETED', 720000000.00),
    ('S008', '2026-10-22 13:15:00', 'HCM', 'COMPLETED', 680000000.00);
