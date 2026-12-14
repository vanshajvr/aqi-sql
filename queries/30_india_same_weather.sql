-- 30_india_same_weather.sql
-- How much of the plain's extra winter pollution is the weather?
-- Pre-registered: analysis_plans/india_winter_preregistration.md, section 2.
--
-- Plain and Rest city-days sorted into the same weather buckets as query 13
-- (mixing height x wind speed, dry days only). A bucket counts if each group
-- has >= 10 city-days in it from >= 2 cities. Ratios are of geometric means
-- (PM2.5 is skewed, and ratios average properly on the log scale).
--
--   raw gap           plain / rest over all days in the buckets that count
--   same-weather gap  plain / rest within each bucket, weighted by plain days
--   weather's share   1 - ln(same-weather gap) / ln(raw gap), worked out by
--                     india_winter.py from the rows below
--
-- One row per bucket; `counts` = 1 marks those used.
WITH binned AS (
    SELECT
        c.city_group,
        d.city,
        LN(d.pm25) AS ln_pm25,
        CASE
            WHEN w.mixing_height_mean_m < 250 THEN 1
            WHEN w.mixing_height_mean_m < 350 THEN 2
            WHEN w.mixing_height_mean_m < 450 THEN 3
            WHEN w.mixing_height_mean_m < 600 THEN 4
            WHEN w.mixing_height_mean_m < 800 THEN 5
            ELSE 6
        END AS mixing_bin,
        CASE
            WHEN w.wind_speed_kmh < 5 THEN 1
            WHEN w.wind_speed_kmh < 8 THEN 2
            WHEN w.wind_speed_kmh < 12 THEN 3
            ELSE 4
        END AS wind_bin
    FROM india_city_days d
    JOIN india_cities c USING (city)
    JOIN india_weather w ON w.city = d.city AND w.date = d.date
    WHERE d.source = 'OpenAQ'
      AND d.date BETWEEN '2025-11-01' AND '2026-02-28'
      AND c.city_group IN ('Plain', 'Rest')
      AND w.rain_mm < 1
      AND w.mixing_height_mean_m IS NOT NULL
),
buckets AS (
    SELECT
        mixing_bin,
        wind_bin,
        SUM(city_group = 'Plain') AS plain_days,
        SUM(city_group = 'Rest') AS rest_days,
        COUNT(DISTINCT CASE WHEN city_group = 'Plain' THEN city END) AS plain_cities,
        COUNT(DISTINCT CASE WHEN city_group = 'Rest' THEN city END) AS rest_cities,
        AVG(CASE WHEN city_group = 'Plain' THEN ln_pm25 END) AS plain_ln,
        AVG(CASE WHEN city_group = 'Rest' THEN ln_pm25 END) AS rest_ln
    FROM binned
    GROUP BY mixing_bin, wind_bin
)
SELECT
    mixing_bin,
    wind_bin,
    plain_days,
    rest_days,
    plain_cities,
    rest_cities,
    ROUND(EXP(plain_ln), 1) AS plain_pm25,
    ROUND(EXP(rest_ln), 1) AS rest_pm25,
    ROUND(EXP(plain_ln - rest_ln), 2) AS gap,
    (plain_days >= 10 AND rest_days >= 10 AND plain_cities >= 2 AND rest_cities >= 2) AS counts
FROM buckets
ORDER BY mixing_bin, wind_bin;
