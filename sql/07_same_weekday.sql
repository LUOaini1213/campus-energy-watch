-- 7. 规则一：今天本来该用多少 = 过去 4 周同一个星期几的中位数。
-- 每块表看两条线：全天用量（day）和夜间用量（night），上下接起来，后面就只用写一遍。
CREATE OR REPLACE TABLE rule1 AS
WITH two_lines AS (
    SELECT building_id, meter, 'day' AS part, d, dow, kwh_day AS kwh FROM daily
    UNION ALL
    SELECT building_id, meter, 'night' AS part, d, dow, kwh_night AS kwh FROM daily
)
SELECT building_id, meter, part, d, kwh,
       CASE WHEN COUNT(kwh) OVER past >= 2 THEN MEDIAN(kwh) OVER past END AS expected
FROM two_lines
WINDOW past AS (PARTITION BY building_id, meter, part, dow
                ORDER BY d ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING);
