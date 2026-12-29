-- 5. 夜间底数占比、周末和工作日之比。
-- 夜间底数占比 = 0 点到 6 点平均每小时用量 ÷ 全天平均每小时用量。1 表示半夜和白天用得一样多。
-- 周末和工作日之比 = 周末日均 ÷ 工作日日均（假日不算进任何一边）。
SELECT building_id, meter,
       (SUM(kwh_night) / 6) / (SUM(kwh_day) / 24)                               AS night_share,
       AVG(kwh_day) FILTER (is_weekend AND NOT is_holiday)
         / AVG(kwh_day) FILTER (NOT is_weekend AND NOT is_holiday)              AS weekend_ratio,
       COUNT(*)                                                                 AS days
FROM daily
WHERE year(d) = $year AND kwh_day IS NOT NULL AND kwh_night IS NOT NULL
GROUP BY building_id, meter
ORDER BY meter, night_share DESC;
