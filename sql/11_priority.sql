-- 11. 今天先查哪几栋：看最近 7 天，每栋楼大概多花了多少钱，多的排前面。
-- 一块表一周加起来没有多用，就按 0 算，不拿去抵别的表。
WITH week AS (
    SELECT building_id, meter, SUM(kwh - expected) AS extra_kwh, SUM(kwh) AS used_kwh,
           BOOL_OR(is_alarm) AS alarmed
    FROM alarm
    WHERE d BETWEEN $day::DATE - 6 AND $day::DATE
    GROUP BY building_id, meter
),
per_building AS (
    SELECT w.building_id,
           SUM(GREATEST(w.extra_kwh, 0) * p.usd)                          AS waste_usd,
           SUM(w.used_kwh * p.usd)                                        AS spend_usd,
           ARG_MAX(w.meter, GREATEST(w.extra_kwh, 0) * p.usd)             AS main_meter,
           BOOL_OR(w.alarmed)                                             AS alarmed
    FROM week w JOIN price p USING (meter)
    GROUP BY w.building_id
)
SELECT r.*, b.name, b.usage, b.sqm,
       RANK() OVER (ORDER BY waste_usd DESC) AS check_order,
       RANK() OVER (ORDER BY spend_usd DESC) AS spend_order
FROM per_building r JOIN building b USING (building_id)
ORDER BY check_order;
