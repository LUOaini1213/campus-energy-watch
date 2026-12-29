-- 第 4 步：以前有没有过？数一数这块表过去有多少天达到这次的水平（这次每天用量的中位数）。
WITH this_time AS (
    SELECT MEDIAN(kwh_day) AS level_day, MEDIAN(kwh_night) AS level_night
    FROM daily
    WHERE building_id = $building AND meter = $meter AND d BETWEEN $from::DATE AND $to::DATE
)
SELECT ANY_VALUE(t.level_day) AS level_day, ANY_VALUE(t.level_night) AS level_night,
       COUNT(*) FILTER (y.kwh_day >= t.level_day)     AS past_days_as_high,
       COUNT(*) FILTER (y.kwh_night >= t.level_night) AS past_nights_as_high,
       COUNT(y.kwh_day) AS past_days, MAX(y.kwh_night) AS highest_past_night
FROM daily y CROSS JOIN this_time t
WHERE y.building_id = $building AND y.meter = $meter AND y.d < $from::DATE;
