-- 10. 把一天天的报警合成一件件事：同一块表，中间最多空两天的算同一件。
-- 和上一次报警隔了超过 3 天就是新的一件，累加起来就是编号。
WITH marked AS (
    SELECT building_id, meter, d,
           CASE WHEN d - LAG(d) OVER (PARTITION BY building_id, meter ORDER BY d) <= 3
                THEN 0 ELSE 1 END AS is_new
    FROM alarm
    WHERE is_alarm AND d BETWEEN $first AND $last
),
numbered AS (
    SELECT *, SUM(is_new) OVER (PARTITION BY building_id, meter ORDER BY d) AS event_no
    FROM marked
),
events AS (  -- 连续两天才报，所以事情是从第一次报警的前一天开始的
    SELECT building_id, meter, event_no, MIN(d) - 1 AS from_day, MAX(d) AS to_day, COUNT(*) AS alarm_days
    FROM numbered
    GROUP BY building_id, meter, event_no
)
SELECT e.building_id, e.meter, e.from_day, e.to_day, e.to_day - e.from_day + 1 AS span_days, e.alarm_days,
       SUM(a.kwh) AS used_kwh, SUM(a.expected) AS expected_kwh,
       SUM(a.kwh - a.expected) AS extra_kwh, SUM(a.kwh - a.expected) * ANY_VALUE(p.usd) AS extra_usd
FROM events e
JOIN alarm a ON a.building_id = e.building_id AND a.meter = e.meter AND a.d BETWEEN e.from_day AND e.to_day
JOIN price p ON p.meter = e.meter
GROUP BY ALL
ORDER BY extra_usd DESC;
