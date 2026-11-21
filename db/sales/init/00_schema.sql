CREATE TABLE orders (
    order_id TEXT PRIMARY KEY,
    order_date DATE NOT NULL,
    order_status TEXT NOT NULL CHECK (order_status IN ('completed', 'cancelled')),
    gross_amount NUMERIC(18, 2) NOT NULL CHECK (gross_amount >= 0),
    discount_amount NUMERIC(18, 2) NOT NULL CHECK (discount_amount >= 0),
    CHECK (discount_amount <= gross_amount)
);
CREATE INDEX orders_period_status_idx ON orders (order_date, order_status);
CREATE TABLE refunds (
    refund_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    refunded_at DATE NOT NULL,
    refund_amount NUMERIC(18, 2) NOT NULL CHECK (refund_amount >= 0)
);
CREATE INDEX refunds_order_date_idx ON refunds (order_id, refunded_at);
CREATE TABLE order_attribution (
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    campaign_id TEXT NOT NULL,
    credit_weight NUMERIC(8, 6) NOT NULL CHECK (credit_weight > 0 AND credit_weight <= 1),
    PRIMARY KEY (order_id, campaign_id)
);
CREATE INDEX attribution_campaign_idx ON order_attribution (campaign_id);
