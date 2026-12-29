-- 9. 打分和报警。分数 =（今天的偏差 − 近 28 天偏差的中位数）÷ 离差；全天和夜间取大的。
-- 连续两天都超过报警线才报，所以拿今天和昨天里小的那个去比。
-- expected_use 是一个视图，指向规则一、规则二或树模型的预期值；换算法只换它，这条查询不动。
CREATE OR REPLACE TABLE alarm AS
WITH near AS (
    SELECT *, kwh - expected AS err,
           MEDIAN(kwh - expected) OVER last28 AS centre,
           MAD(kwh - expected)    OVER last28 AS spread,
           MEDIAN(kwh)            OVER last28 AS usual,
           COUNT(kwh - expected)  OVER last28 AS n
    FROM expected_use
    WINDOW last28 AS (PARTITION BY building_id, meter, part
                      ORDER BY d ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING)
),
scored AS (
    SELECT *, CASE WHEN n >= 14 THEN
                  (err - centre) / GREATEST(1.4826 * spread, 0.03 * GREATEST(usual, mean_2016)) END AS z
    FROM near
),
per_day AS (
    SELECT building_id, meter, d,
           MAX(kwh) FILTER (part = 'day') AS kwh, MAX(expected) FILTER (part = 'day') AS expected,
           CASE WHEN MAX(z) FILTER (part = 'day') IS NOT NULL THEN MAX(z) END AS score
    FROM scored
    GROUP BY building_id, meter, d
),
two_days AS (
    SELECT *, LAG(score) OVER (PARTITION BY building_id, meter ORDER BY d) AS score_yesterday
    FROM per_day
)
SELECT p.*, l.line,
       CASE WHEN score_yesterday IS NOT NULL AND score IS NOT NULL
            THEN LEAST(score, score_yesterday) END                 AS score2,
       COALESCE(LEAST(score, score_yesterday) > l.line
                AND score_yesterday IS NOT NULL AND score IS NOT NULL, FALSE) AS is_alarm
FROM two_days p JOIN alarm_line l USING (meter);
