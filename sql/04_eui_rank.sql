-- 4. 每平方米用能，以及在同类楼里排第几。
-- 每平方米用能 = 一年里日用量的平均 × 365 ÷ 面积。缺数的天不影响平均。
WITH per_year AS (
    SELECT building_id, meter, AVG(kwh_day) * 365 AS kwh_year
    FROM daily
    WHERE year(d) = $year
    GROUP BY building_id, meter
),
per_sqm AS (
    SELECT y.building_id, b.usage, y.meter, b.sqm, y.kwh_year, y.kwh_year / b.sqm AS kwh_per_sqm
    FROM per_year y JOIN building b USING (building_id)
)
SELECT *,
       MEDIAN(kwh_per_sqm) OVER (PARTITION BY usage, meter)                       AS peer_median,
       kwh_per_sqm / MEDIAN(kwh_per_sqm) OVER (PARTITION BY usage, meter)         AS times_of_peer,
       RANK() OVER (PARTITION BY usage, meter ORDER BY kwh_per_sqm DESC)          AS peer_rank,
       COUNT(*) OVER (PARTITION BY usage, meter)                                  AS peers
FROM per_sqm
ORDER BY meter, usage, peer_rank;
