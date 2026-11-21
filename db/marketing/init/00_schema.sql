CREATE TABLE campaigns (
    campaign_id TEXT PRIMARY KEY,
    campaign_name TEXT NOT NULL,
    channel TEXT NOT NULL
);
CREATE TABLE ad_spend (
    spend_id TEXT PRIMARY KEY,
    spend_date DATE NOT NULL,
    campaign_id TEXT NOT NULL REFERENCES campaigns(campaign_id),
    spend NUMERIC(18, 2) NOT NULL CHECK (spend >= 0),
    attributed_revenue NUMERIC(18, 2) NOT NULL CHECK (attributed_revenue >= 0)
);
CREATE INDEX ad_spend_period_campaign_idx ON ad_spend (spend_date, campaign_id);
