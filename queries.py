"""
queries.py - one builder per workload question. Each takes a Filters object and returns
(sql, params, note). Values always travel as query parameters, never pasted into the SQL.
"""
from dataclasses import dataclass
from typing import Any, Optional

from db import DATASET, END_YEAR, START_YEAR, int_param, value_param


@dataclass
class Filters:
    state: Optional[Any] = None          # None = all states
    hour_min: Optional[int] = None       # None = any hour
    hour_max: Optional[int] = None
    year_min: int = START_YEAR
    year_max: int = END_YEAR
    design: str = "before"               # "before" = seeded tables, "after" = tuned tables

    def describe(self):
        hours = "any" if self.hour_min is None else f"{self.hour_min}-{self.hour_max}"
        return (f"state={self.state or 'all'}, hours={hours}, "
                f"years={self.year_min}-{self.year_max}, design={self.design}")


TUNED = {"accident", "vehicle", "person", "distract", "drimpair"}


def tbl(name, f):
    suffix = "_tuned" if f.design == "after" and name in TUNED else ""
    return f"{DATASET}.{name}{suffix}"


def conds(f, alias="", hour=False):
    """WHERE pieces for the filters a table can honour. Returns (clauses, params)."""
    p = f"{alias}." if alias else ""
    clauses = [f"{p}L_YEAR BETWEEN @y0 AND @y1"]
    params = [int_param("y0", f.year_min), int_param("y1", f.year_max)]
    if f.state is not None:
        clauses.append(f"{p}STATE = @state")
        params.append(value_param("state", f.state))
    if hour and f.hour_min is not None:
        clauses.append(f"{p}HOUR BETWEEN @h0 AND @h1")
        params += [int_param("h0", f.hour_min), int_param("h1", f.hour_max)]
    return clauses, params


def where(clauses):
    return "WHERE " + "\n  AND ".join(clauses)


NO_HOUR = "note: hour filter ignored (this table has no HOUR column)"


def q1(f):
    c, p = conds(f, hour=True)
    if f.design == "after" and f.hour_min is None:  # summary table cannot filter by hour
        sql = f"""
SELECT L_YEAR, STATE, fatal_crash_count, total_fatalities
FROM {DATASET}.accident_summary
{where(c)}
ORDER BY L_YEAR, fatal_crash_count DESC, STATE"""
    else:
        sql = f"""
SELECT L_YEAR, STATE, COUNT(*) AS fatal_crash_count, IFNULL(SUM(FATALS), 0) AS total_fatalities
FROM {tbl('accident', f)}
{where(c)}
GROUP BY L_YEAR, STATE
ORDER BY L_YEAR, fatal_crash_count DESC, STATE"""
    return sql, p, ""


def q2(f):
    c, p = conds(f, hour=True)
    if f.design == "after" and f.hour_min is None:
        sql = f"""
SELECT L_YEAR, STATE, fatal_crash_count, alcohol_involved_crash_count,
  ROUND(100 * alcohol_involved_crash_count / fatal_crash_count, 2) AS alcohol_involved_percentage
FROM {DATASET}.accident_summary
{where(c)}
ORDER BY L_YEAR, alcohol_involved_percentage DESC, STATE"""
    else:
        sql = f"""
SELECT L_YEAR, STATE, COUNT(*) AS fatal_crash_count,
  COUNTIF(IFNULL(DRUNK_DR, 0) > 0) AS alcohol_involved_crash_count,
  ROUND(100 * COUNTIF(IFNULL(DRUNK_DR, 0) > 0) / COUNT(*), 2) AS alcohol_involved_percentage
FROM {tbl('accident', f)}
{where(c)}
GROUP BY L_YEAR, STATE
ORDER BY L_YEAR, alcohol_involved_percentage DESC, STATE"""
    return sql, p, ""


def q3(f):
    c, p = conds(f)  # state + year on the impairment table
    outer = ""
    if f.hour_min is not None:  # hour lives on accident, so filter after the join
        outer = "WHERE accident.HOUR BETWEEN @h0 AND @h1"
        p = p + [int_param("h0", f.hour_min), int_param("h1", f.hour_max)]
    sql = f"""
SELECT r.L_YEAR, r.STATE, r.DRIMPAIR, COUNT(*) AS crash_count, SUM(accident.FATALS) AS total_fatalities
FROM (
  SELECT DISTINCT L_YEAR, STATE, ST_CASE, DRIMPAIR
  FROM {tbl('drimpair', f)} AS dr
  {where(c + ["DRIMPAIR IS NOT NULL", "DRIMPAIR != ''"])}
) AS r
JOIN {tbl('accident', f)} AS accident
  ON r.L_YEAR = accident.L_YEAR AND r.ST_CASE = accident.ST_CASE
{outer}
GROUP BY r.L_YEAR, r.STATE, r.DRIMPAIR
ORDER BY r.L_YEAR, total_fatalities DESC, r.STATE, r.DRIMPAIR"""
    return sql, p, ""


def q4(f):
    c, p = conds(f, "a", hour=True)
    sql = f"""
WITH distracted_crashes AS (
  SELECT DISTINCT L_YEAR, ST_CASE
  FROM {tbl('distract', f)}
  WHERE L_YEAR BETWEEN @y0 AND @y1
    AND MDRDSTRD IS NOT NULL
    AND TRIM(CAST(MDRDSTRD AS STRING)) NOT IN ('', '0')
)
SELECT
  a.L_YEAR,
  CASE
    WHEN a.HOUR BETWEEN 0 AND 5 THEN '00:00-05:59'
    WHEN a.HOUR BETWEEN 6 AND 11 THEN '06:00-11:59'
    WHEN a.HOUR BETWEEN 12 AND 17 THEN '12:00-17:59'
    WHEN a.HOUR BETWEEN 18 AND 23 THEN '18:00-23:59'
    ELSE 'Unknown'
  END AS time_of_day,
  COUNT(*) AS total_crashes,
  COUNTIF(d.ST_CASE IS NOT NULL) AS distracted_crashes,
  SUM(a.FATALS) AS total_fatalities,
  SUM(IF(d.ST_CASE IS NOT NULL, a.FATALS, 0)) AS distracted_fatalities
FROM {tbl('accident', f)} AS a
LEFT JOIN distracted_crashes AS d ON a.L_YEAR = d.L_YEAR AND a.ST_CASE = d.ST_CASE
{where(c)}
GROUP BY a.L_YEAR, time_of_day
ORDER BY a.L_YEAR, distracted_crashes DESC"""
    return sql, p, ""


def q5(f):
    c, p = conds(f, "v")
    sql = f"""
WITH distracted AS (
  SELECT DISTINCT L_YEAR, ST_CASE, VEH_NO
  FROM {tbl('distract', f)}
  WHERE L_YEAR BETWEEN @y0 AND @y1
    AND MDRDSTRD IS NOT NULL
    AND TRIM(CAST(MDRDSTRD AS STRING)) NOT IN ('', '0')
),
impaired AS (
  SELECT DISTINCT L_YEAR, ST_CASE, VEH_NO
  FROM {tbl('drimpair', f)} AS dr
  WHERE L_YEAR BETWEEN @y0 AND @y1
    AND DRIMPAIR IS NOT NULL
    AND TRIM(CAST(DRIMPAIR AS STRING)) NOT IN ('', '0')
)
SELECT
  v.STATE,
  v.BODY_TYP AS vehicle_type,
  COUNTIF(d.ST_CASE IS NOT NULL) AS distracted_vehicles,
  COUNTIF(i.ST_CASE IS NOT NULL) AS impaired_vehicles,
  ROUND(100 * COUNTIF(d.ST_CASE IS NOT NULL) / COUNT(*), 2) AS distracted_percentage,
  ROUND(100 * COUNTIF(i.ST_CASE IS NOT NULL) / COUNT(*), 2) AS impaired_percentage
FROM {tbl('vehicle', f)} AS v
LEFT JOIN distracted AS d ON v.L_YEAR = d.L_YEAR AND v.ST_CASE = d.ST_CASE AND v.VEH_NO = d.VEH_NO
LEFT JOIN impaired AS i ON v.L_YEAR = i.L_YEAR AND v.ST_CASE = i.ST_CASE AND v.VEH_NO = i.VEH_NO
{where(c)}
GROUP BY v.STATE, vehicle_type
ORDER BY v.STATE, distracted_percentage DESC, impaired_percentage DESC"""
    return sql, p, NO_HOUR if f.hour_min is not None else ""


def q6(f):
    c, p = conds(f)
    sql = f"""
SELECT
  STATE,
  REST_USE AS safety_equipment,
  COUNT(*) AS total_occupants,
  COUNTIF(SAFE_CAST(INJ_SEV AS INT64) IN (3, 4)) AS fatal_or_severe_injuries,
  ROUND(100 * COUNTIF(SAFE_CAST(INJ_SEV AS INT64) IN (3, 4)) / COUNT(*), 2) AS fatal_or_severe_percentage
FROM {tbl('person', f)}
{where(c + ["REST_USE IS NOT NULL"])}
GROUP BY STATE, safety_equipment
ORDER BY STATE, fatal_or_severe_percentage DESC"""
    return sql, p, NO_HOUR if f.hour_min is not None else ""


def q9(f):
    """Historical pattern for a state and hours of travel (flagged crashes are excluded)."""
    c, p = conds(f, hour=True)
    sql = f"""
SELECT
  L_YEAR,
  COUNT(*) AS fatal_crash_count,
  IFNULL(SUM(FATALS), 0) AS total_fatalities,
  COUNTIF(IFNULL(DRUNK_DR, 0) > 0) AS alcohol_involved_crash_count
FROM {tbl('accident', f)}
{where(c + ["NOT IFNULL(is_flagged, FALSE)"])}
GROUP BY L_YEAR
ORDER BY L_YEAR"""
    return sql, p, ""


def crash_list(f, limit=20):
    """Individual crashes matching the filters (to pick one to flag)."""
    c, p = conds(f, hour=True)
    sql = f"""
SELECT L_YEAR, ST_CASE, STATE, HOUR, FATALS, is_flagged
FROM {tbl('accident', f)}
{where(c)}
ORDER BY L_YEAR, ST_CASE
LIMIT {int(limit)}"""
    return sql, p, ""


QUESTIONS = {
    1: ("Which states had the most fatal crashes, and how did trends vary over time?", q1),
    2: ("What percentage of fatal crashes involved an alcohol-impaired driver?", q2),
    3: ("Which impairment categories had the most fatalities, by state and year?", q3),
    4: ("How does time of day affect distracted-driving crashes?", q4),
    5: ("Does vehicle type correlate with distracted or impaired driving?", q5),
    6: ("Which safety equipment goes with the highest fatal/severe injury rates?", q6),
    9: ("Historical fatal-crash pattern for a state and hours of travel", q9),
}
