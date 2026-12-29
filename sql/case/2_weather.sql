-- 第 2 步：是不是天气？找这栋楼以前气温差不多（同一个 3 度档）、同样是上班日或休息日的日子，平均用多少。
WITH tagged AS (
    SELECT meter, d, kwh_day, FLOOR(temp_c / 3) AS temp_band, (is_weekend OR is_holiday) AS off_day
    FROM daily
    WHERE building_id = $building AND kwh_day IS NOT NULL
),
usual AS (
    SELECT meter, temp_band, off_day, AVG(kwh_day) AS usual_kwh, COUNT(*) AS n
    FROM tagged
    WHERE d < $from::DATE
    GROUP BY meter, temp_band, off_day
)
SELECT t.meter, COUNT(*) AS days, SUM(t.kwh_day) AS used_kwh, SUM(u.usual_kwh) AS usual_kwh,
       SUM(t.kwh_day - u.usual_kwh) AS extra_kwh, SUM(t.kwh_day) / SUM(u.usual_kwh) - 1 AS extra_share,
       MIN(u.n) AS fewest_past_days
FROM tagged t JOIN usual u USING (meter, temp_band, off_day)
WHERE t.d BETWEEN $from::DATE AND $to::DATE
GROUP BY t.meter
ORDER BY extra_share DESC;
