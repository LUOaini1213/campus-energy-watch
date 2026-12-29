-- 第 6 步：真去用的话，这栋楼哪天才会被看到？每天按最近 7 天的多用量排队，看它排第几。
-- list_order 只按多用多少排；alarm_first 先排报了警的，再按多用多少排。$meter 写 all 就是三种表折成钱加起来。
WITH days AS (
    SELECT UNNEST(RANGE($from::DATE + 1, $to::DATE + 1, INTERVAL 1 DAY))::DATE AS today
),
week AS (
    SELECT today, building_id, meter, SUM(kwh - expected) AS extra_kwh, BOOL_OR(is_alarm) AS alarmed
    FROM alarm JOIN days ON d BETWEEN today - 6 AND today
    WHERE $meter = 'all' OR meter = $meter
    GROUP BY today, building_id, meter
),
per_building AS (
    SELECT today, building_id, SUM(GREATEST(extra_kwh, 0) * usd) AS waste_usd, BOOL_OR(alarmed) AS alarmed
    FROM week JOIN price USING (meter)
    GROUP BY today, building_id
),
ranked AS (
    SELECT *, RANK() OVER (PARTITION BY today ORDER BY waste_usd DESC)               AS list_order,
           RANK() OVER (PARTITION BY today ORDER BY alarmed DESC, waste_usd DESC)    AS alarm_first,
           COUNT(*) FILTER (alarmed) OVER (PARTITION BY today)                       AS buildings_alarmed
    FROM per_building
)
SELECT today, list_order, alarm_first, alarmed, buildings_alarmed
FROM ranked
WHERE building_id = $building
ORDER BY today;
