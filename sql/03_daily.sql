-- 3. 从小时到天：一块表一天一行，带上当天气温和是不是周末、假日。
-- 有效小时够 20 个才算数，日用量 = 有效小时平均 × 24；夜间是 0 点到 6 点。
-- 留 4 位小数：多线程相加的先后不同，最后几位会变，不去掉就没法每次算出一模一样的结果。
CREATE OR REPLACE TABLE daily AS
WITH day_use AS (
    SELECT building_id, meter, ts::DATE AS d,
           COUNT(*) FILTER (flag = 'ok')                                AS good_hours,
           ROUND(AVG(kwh) FILTER (flag = 'ok') * 24, 4)                 AS kwh_day,
           COUNT(*) FILTER (flag = 'ok' AND hour(ts) < 6)               AS good_night_hours,
           ROUND(AVG(kwh) FILTER (flag = 'ok' AND hour(ts) < 6) * 6, 4) AS kwh_night
    FROM hour_flag
    GROUP BY building_id, meter, ts::DATE
),
day_weather AS (
    SELECT ts::DATE AS d, ROUND(AVG(temp_c), 4) AS temp_c, MAX(temp_c) AS temp_max,
           MIN(temp_c) AS temp_min, ROUND(AVG(dew_c), 4) AS dew_c
    FROM weather_hour
    GROUP BY ts::DATE
)
SELECT u.building_id, u.meter, u.d, c.dow, c.is_weekend, c.is_holiday,
       w.temp_c, w.temp_max, w.temp_min, w.dew_c, u.good_hours,
       CASE WHEN u.good_hours >= 20 THEN u.kwh_day END                               AS kwh_day,
       CASE WHEN u.good_hours >= 20 AND u.good_night_hours >= 5 THEN u.kwh_night END AS kwh_night
FROM day_use u
JOIN calendar c USING (d)
LEFT JOIN day_weather w USING (d);
