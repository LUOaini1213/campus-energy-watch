-- 12. 查一栋楼时用：出事那几天和之前比，每个钟点差多少。上班日和休息日分开看。
SELECT hour(h.ts) AS hour_of_day, (c.is_weekend OR c.is_holiday) AS off_day,
       AVG(h.kwh) FILTER (c.d BETWEEN $before_from::DATE AND $before_to::DATE) AS before_kwh,
       AVG(h.kwh) FILTER (c.d BETWEEN $from::DATE AND $to::DATE)               AS during_kwh,
       AVG(h.kwh) FILTER (c.d BETWEEN $from::DATE AND $to::DATE)
         - AVG(h.kwh) FILTER (c.d BETWEEN $before_from::DATE AND $before_to::DATE) AS more_kwh
FROM hour_flag h
JOIN calendar c ON c.d = h.ts::DATE
WHERE h.building_id = $building AND h.meter = $meter AND h.flag = 'ok'
  AND c.d BETWEEN $before_from::DATE AND $to::DATE
GROUP BY hour_of_day, off_day
ORDER BY off_day, hour_of_day;
