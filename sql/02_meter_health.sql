-- 2. 每块表的体检单：各种坏法各占多少小时，坏得最多的排前面。
SELECT building_id, meter,
       COUNT(*)                                             AS hours,
       COUNT(*) FILTER (flag = 'missing')                   AS missing,
       COUNT(*) FILTER (flag = 'negative')                  AS negative,
       COUNT(*) FILTER (flag = 'zero')                      AS zero,
       COUNT(*) FILTER (flag = 'stuck')                     AS stuck,
       COUNT(*) FILTER (flag = 'spike')                     AS spike,
       COUNT(*) FILTER (flag <> 'ok') * 1.0 / COUNT(*)      AS bad_share,
       RANK() OVER (PARTITION BY meter
                    ORDER BY COUNT(*) FILTER (flag <> 'ok') DESC) AS worst_rank
FROM hour_flag
GROUP BY building_id, meter
ORDER BY bad_share DESC, building_id, meter;
