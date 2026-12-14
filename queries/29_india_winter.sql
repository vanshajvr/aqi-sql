-- 29_india_winter.sql
-- Is winter smog Delhi's problem, or the whole northern plain's?
-- Pre-registered: analysis_plans/india_winter_preregistration.md, section 1.
--
-- Each city's mean PM2.5 over winter 2025-26, as a share of Delhi's. The
-- verdict (Reach and Divide, with intervals) is computed from this table by
-- india_winter.py into results/india_winter_test.csv.
--
-- Choices, all fixed in the plan:
--  * a city-day is the mean of the city's steady stations (view
--    india_city_days: a value on >= 75% of the winter days the city has any),
--    with at least 2 reporting
--  * only COMMON days, when at least 15 of the 19 cities have a city-day, so
--    every city is averaged over the same calendar
--  * a city present on under 60% of those days is dropped (none is)
WITH winter AS (
    SELECT city, date, pm25
    FROM india_city_days
    WHERE source = 'OpenAQ' AND date BETWEEN '2025-11-01' AND '2026-02-28'
),
common_days AS (
    SELECT date FROM winter GROUP BY date HAVING COUNT(*) >= 15
),
city_means AS (
    SELECT
        w.city,
        COUNT(*) AS n_days,
        AVG(w.pm25) AS mean_pm25,
        100.0 * AVG(w.pm25 > 60) AS pct_over_60,
        100.0 * AVG(w.pm25 > 120) AS pct_over_120,
        100.0 * AVG(w.pm25 > 250) AS pct_over_250
    FROM winter w
    JOIN common_days USING (date)
    GROUP BY w.city
    HAVING COUNT(*) >= 0.6 * (SELECT COUNT(*) FROM common_days)
)
SELECT
    c.city_group,
    m.city,
    (SELECT COUNT(*) FROM india_panel p WHERE p.city = m.city AND p.source = 'OpenAQ') AS n_stations,
    m.n_days,
    ROUND(m.mean_pm25, 1) AS mean_pm25,
    ROUND(m.mean_pm25 / (SELECT mean_pm25 FROM city_means WHERE city = 'Delhi'), 3) AS vs_delhi,
    ROUND(m.pct_over_60, 1) AS pct_over_60,
    ROUND(m.pct_over_120, 1) AS pct_over_120,
    ROUND(m.pct_over_250, 1) AS pct_over_250
FROM city_means m
JOIN india_cities c USING (city)
ORDER BY m.mean_pm25 DESC;
