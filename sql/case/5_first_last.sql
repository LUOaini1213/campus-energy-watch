-- 第 5 步：从哪天到哪天？找「夜间用量超过出事前 28 晚中位数 2 倍」的最长连续段。
-- 日期减去它在队伍里的序号，连续的日子会得到同一个数，这就是同一段。
WITH usual AS (
    SELECT MEDIAN(kwh_night) AS usual_night
    FROM daily
    WHERE building_id = $building AND meter = $meter AND d BETWEEN $from::DATE - 28 AND $from::DATE - 1
),
high AS (
    SELECT d, kwh_night, u.usual_night, d - ROW_NUMBER() OVER (ORDER BY d)::INT AS block
    FROM daily CROSS JOIN usual u
    WHERE building_id = $building AND meter = $meter AND d >= $from::DATE AND kwh_night > 2 * u.usual_night
)
SELECT MIN(d) AS first_night, MAX(d) AS last_night, COUNT(*) AS nights,
       AVG(kwh_night) / 6 AS kwh_per_hour, ANY_VALUE(usual_night) / 6 AS usual_per_hour
FROM high
GROUP BY block
ORDER BY nights DESC
LIMIT 1;
