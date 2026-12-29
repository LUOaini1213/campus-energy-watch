-- 1. 给每个小时的读数贴标签：好的写 ok，坏的写清为什么坏。
-- 「连续不变」的找法：和上一小时不一样就算新的一段，把「新的一段」累加起来就是段号，再数每段多长。
CREATE OR REPLACE TABLE hour_flag AS
WITH marked AS (
    SELECT building_id, meter, ts, kwh,
           CASE WHEN kwh IS NOT DISTINCT FROM
                     LAG(kwh) OVER (PARTITION BY building_id, meter ORDER BY ts)
                THEN 0 ELSE 1 END AS is_new
    FROM reading
),
runs AS (
    SELECT *, SUM(is_new) OVER (PARTITION BY building_id, meter ORDER BY ts) AS run_id
    FROM marked
),
sized AS (
    SELECT *, COUNT(*) OVER (PARTITION BY building_id, meter, run_id) AS run_hours
    FROM runs
),
top AS (  -- 尖峰门槛只看训练期，不偷看后面
    SELECT building_id, meter, quantile_cont(kwh, 0.99) AS p99
    FROM reading
    WHERE kwh > 0 AND ts < TIMESTAMP '2017-03-01'
    GROUP BY building_id, meter
)
SELECT s.building_id, s.meter, s.ts, s.kwh,
       CASE WHEN s.kwh IS NULL                              THEN 'missing'
            WHEN s.kwh < 0                                  THEN 'negative'
            WHEN s.kwh = 0 AND s.meter = 'electricity'      THEN 'zero'
            WHEN s.kwh <> 0 AND s.run_hours >= 24           THEN 'stuck'
            WHEN s.kwh > 4 * t.p99                          THEN 'spike'
            ELSE 'ok' END AS flag
FROM sized s LEFT JOIN top t USING (building_id, meter);
