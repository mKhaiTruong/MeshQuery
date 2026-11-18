CREATE TABLE ride_trips (
    trip_id VARCHAR(20) PRIMARY KEY,
    completed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    region_code VARCHAR(10) NOT NULL CHECK (region_code IN ('HN', 'HCM')),
    trip_status VARCHAR(20) NOT NULL,
    fare_amount NUMERIC(15, 2) NOT NULL CHECK (fare_amount >= 0)
);

CREATE INDEX idx_ride_month_region ON ride_trips (completed_at, region_code);

-- Synthetic data in VND, business timestamps in Asia/Ho_Chi_Minh.
-- CANCELLED rows demonstrate that status filters must be applied.
INSERT INTO ride_trips
    (trip_id, completed_at, region_code, trip_status, fare_amount)
VALUES
    ('T001', '2026-09-08 08:00:00', 'HN',  'COMPLETED', 100000.00),
    ('T002', '2026-09-15 19:00:00', 'HN',  'COMPLETED', 150000.00),
    ('T003', '2026-09-10 07:30:00', 'HCM', 'COMPLETED', 120000.00),
    ('T004', '2026-09-21 20:00:00', 'HCM', 'CANCELLED', 130000.00),
    ('T005', '2026-10-06 09:00:00', 'HN',  'COMPLETED', 130000.00),
    ('T006', '2026-10-17 17:00:00', 'HN',  'COMPLETED', 170000.00),
    ('T007', '2026-10-09 12:00:00', 'HCM', 'COMPLETED', 140000.00),
    ('T008', '2026-10-25 18:00:00', 'HCM', 'CANCELLED', 160000.00);
