-- 第 4 步：以前有没有过？数过去有多少天、多少晚达到这次的水平（这次的中位数），分成几次，最长连着几天；
-- 再放宽一点，数有多少晚超过平时的 2 倍（平时 = 出事前 28 晚的中位数）。
WITH this_time AS (
    SELECT MEDIAN(kwh_day) FILTER (d BETWEEN $from::DATE AND $to::DATE)              AS level_day,
           MEDIAN(kwh_night) FILTER (d BETWEEN $from::DATE AND $to::DATE)            AS level_night,
           MEDIAN(kwh_night) FILTER (d BETWEEN $from::DATE - 28 AND $from::DATE - 1) AS usual_night
    FROM daily
    WHERE building_id = $building AND meter = $meter
),
past AS (
    SELECT y.*, t.*, y.kwh_day >= t.level_day AS high,
           LAG(y.kwh_day >= t.level_day) OVER (ORDER BY y.d) AS high_yesterday
    FROM daily y CROSS JOIN this_time t
    WHERE y.building_id = $building AND y.meter = $meter AND y.d < $from::DATE
),
times AS (  -- 前一天不高、今天高，就是新的一次
    SELECT *, SUM(CASE WHEN high AND high_yesterday IS NOT TRUE THEN 1 ELSE 0 END) OVER (ORDER BY d) AS time_no
    FROM past
),
longest AS (
    SELECT COUNT(*) AS n FROM times WHERE high GROUP BY time_no ORDER BY n DESC LIMIT 1
)
SELECT ANY_VALUE(level_day) AS level_day, ANY_VALUE(level_night) AS level_night,
       COUNT(*) FILTER (high)                        AS past_days_as_high,
       MAX(time_no)                                  AS past_times,
       COALESCE((SELECT n FROM longest), 0)          AS longest_days,
       COUNT(*) FILTER (kwh_night >= level_night)    AS past_nights_as_high,
       COUNT(*) FILTER (kwh_night > 2 * usual_night) AS past_nights_over_twice,
       COUNT(kwh_day) AS past_days, COUNT(kwh_night) AS past_nights, MAX(kwh_night) AS highest_past_night,
       MEDIAN(kwh_day) AS usual_day
FROM times;
