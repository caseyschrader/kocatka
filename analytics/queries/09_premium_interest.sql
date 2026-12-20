-- Premium fake-door test: taps on offers that do not exist yet
-- Only taps are logged, nothing is sold. People counts distinct users who tapped.
SELECT
    json_extract(properties, '$.feature') AS feature,
    COUNT(*) AS taps,
    COUNT(DISTINCT user_id) AS people
FROM events
WHERE event_type = 'premium_interest'
GROUP BY feature
ORDER BY taps DESC;
