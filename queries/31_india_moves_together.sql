-- 31_india_moves_together.sql
-- Are Delhi's bad days bad in other cities too?
-- Pre-registered: analysis_plans/india_winter_preregistration.md, section 3.
--
-- For each city, ln(PM2.5) minus its own centred 15-day average (>= 8 days
-- present), so cities can't match just because winter is worse everywhere;
-- then the correlation with Delhi over winter 2025-26. The 15-day windows use
-- the days just outside the winter at each end.
WITH logs AS (
    SELECT city, date, julianday(date) AS jd, LN(pm25) AS ln_pm25
    FROM india_city_days
    WHERE source = 'OpenAQ'
),
anomalies AS (
    SELECT city, date, ln_pm25 - AVG(ln_pm25) OVER w AS anomaly, COUNT(*) OVER w AS n_window
    FROM logs
    WINDOW w AS (PARTITION BY city ORDER BY jd RANGE BETWEEN 7 PRECEDING AND 7 FOLLOWING)
),
winter AS (
    SELECT city, date, anomaly FROM anomalies
    WHERE n_window >= 8 AND date BETWEEN '2025-11-01' AND '2026-02-28'
),
paired AS (
    SELECT w.city, w.anomaly AS y, d.anomaly AS x
    FROM winter w
    JOIN winter d ON d.date = w.date AND d.city = 'Delhi'
    WHERE w.city <> 'Delhi'
)
SELECT
    c.city_group,
    p.city,
    ROUND(SQRT(POWER((c.latitude - d.latitude) * 111, 2)
             + POWER((c.longitude - d.longitude) * 111 * COS(RADIANS(d.latitude)), 2))) AS km_from_delhi,
    COUNT(*) AS n_days,
    ROUND((AVG(x * y) - AVG(x) * AVG(y))
        / SQRT((AVG(x * x) - AVG(x) * AVG(x)) * (AVG(y * y) - AVG(y) * AVG(y))), 3) AS correlation
FROM paired p
JOIN india_cities c USING (city)
JOIN india_cities d ON d.city = 'Delhi'
GROUP BY p.city
ORDER BY correlation DESC;
