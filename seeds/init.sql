-- Create users table
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    signup_date TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    country_code CHAR(2) NOT NULL,
    subscription_tier VARCHAR(50) DEFAULT 'free',
    lifetime_value NUMERIC(10,2) DEFAULT 0.00
);

-- Indexes for filtering
CREATE INDEX IF NOT EXISTS idx_users_country_code ON users(country_code);
CREATE INDEX IF NOT EXISTS idx_users_subscription_tier ON users(subscription_tier);
CREATE INDEX IF NOT EXISTS idx_users_lifetime_value ON users(lifetime_value);

-- Insert 10,000,000 rows using generate_series
INSERT INTO users (name, email, signup_date, country_code, subscription_tier, lifetime_value)
SELECT
    'User ' || gs AS name,
    'user' || gs || '@example.com' AS email,
    NOW() - (random() * interval '365 days') AS signup_date,
    (ARRAY['US','IN','GB','DE','FR','CA','AU','BR','JP','SG'])[floor(random() * 10 + 1)] AS country_code,
    (ARRAY['free','premium','pro'])[floor(random() * 3 + 1)] AS subscription_tier,
    round((random() * 10000)::numeric, 2) AS lifetime_value
FROM generate_series(1, 10000000) AS gs;