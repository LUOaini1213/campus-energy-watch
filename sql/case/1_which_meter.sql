-- 第 1 步：这栋楼哪种表多用了？多多少？
SELECT meter, SUM(kwh) AS used_kwh, SUM(expected) AS expected_kwh,
       SUM(kwh - expected) AS extra_kwh, SUM(kwh) / SUM(expected) - 1 AS extra_share
FROM alarm
WHERE building_id = $building AND d BETWEEN $from::DATE AND $to::DATE
  AND kwh IS NOT NULL AND expected IS NOT NULL
GROUP BY meter
ORDER BY extra_share DESC;
