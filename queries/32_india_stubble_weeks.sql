-- 32_india_stubble_weeks.sql
-- Does the late-October to mid-November excess show up across the plain?
-- Descriptive: analysis_plans/india_winter_preregistration.md, section 4.
--
-- Query 13's method, city by city: each dry day is compared with the same
-- city's days in the same weather bucket (mixing height x wind), where the
-- baseline is every month except October and November, March 2025 to
-- September 2026. A bucket needs >= 10 baseline days. Ratio 1.0 = what the
-- weather explains. Diwali (20 October 2025) falls inside these weeks
-- everywhere, so this can't isolate crop burning.
WITH binned AS (
    SELECT
        d.city,
        d.date,
        d.pm25,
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
    JOIN india_weather w ON w.city = d.city AND w.date = d.date
    WHERE d.source = 'OpenAQ'
      AND w.rain_mm < 1
      AND w.mixing_height_mean_m IS NOT NULL
),
expected AS (
    SELECT city, mixing_bin, wind_bin, AVG(pm25) AS expected_pm25
    FROM binned
    WHERE strftime('%m', date) NOT IN ('10', '11')
    GROUP BY city, mixing_bin, wind_bin
    HAVING COUNT(*) >= 10
)
SELECT
    c.city_group,
    b.city,
    c.longitude,
    COUNT(*) AS n_days,
    ROUND(AVG(b.pm25), 1) AS actual_pm25,
    ROUND(AVG(e.expected_pm25), 1) AS expected_pm25,
    ROUND(AVG(b.pm25) / AVG(e.expected_pm25), 2) AS excess_ratio
FROM binned b
JOIN expected e USING (city, mixing_bin, wind_bin)
JOIN india_cities c USING (city)
WHERE b.date BETWEEN '2025-10-16' AND '2025-11-15'
GROUP BY b.city
ORDER BY c.longitude;
