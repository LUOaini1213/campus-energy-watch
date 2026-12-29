-- 6. 和去年比：直接比，以及把天气拉平以后比。
-- 做法：把去年的每一天按「气温每 3 度一档 × 上班日或休息日」分组，算出每组平均用多少；
-- 今年每一天都去找去年同一组的平均数，加起来就是「天气一样的话，按去年的用法该用多少」。
WITH tagged AS (
    SELECT building_id, meter, d, year(d) AS yr, kwh_day,
           FLOOR(temp_c / 3) AS temp_band, (is_weekend OR is_holiday) AS off_day
    FROM daily
    WHERE kwh_day IS NOT NULL
),
last_year AS (
    SELECT building_id, meter, temp_band, off_day, AVG(kwh_day) AS usual
    FROM tagged
    WHERE yr = 2016
    GROUP BY building_id, meter, temp_band, off_day
    HAVING COUNT(*) >= 3
),
raw AS (
    SELECT building_id, meter,
           AVG(kwh_day) FILTER (yr = 2017) / AVG(kwh_day) FILTER (yr = 2016) - 1 AS plain_change
    FROM tagged
    GROUP BY building_id, meter
)
SELECT t.building_id, t.meter, ANY_VALUE(r.plain_change) AS plain_change,
       SUM(t.kwh_day) / SUM(l.usual) - 1                 AS weather_adjusted_change,
       SUM(t.kwh_day) - SUM(l.usual)                     AS extra_kwh,
       COUNT(*)                                          AS matched_days
FROM tagged t
JOIN last_year l USING (building_id, meter, temp_band, off_day)
JOIN raw r USING (building_id, meter)
WHERE t.yr = 2017
GROUP BY t.building_id, t.meter
ORDER BY t.meter, weather_adjusted_change DESC;
