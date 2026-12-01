"""changes.py - the data-changing operations (Q7 insert, Q8 flag), reset and status."""
import os
import re

import db
import queries
from db import DATASET, END_YEAR, START_YEAR, int_param, run, show

HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC_ACCIDENT = "`bigquery-public-data.dataflix_traffic_safety.accident`"
# every column seed.py copies into accident (is_flagged stays NULL)
COLS = "L_YEAR, STATE, ST_CASE, COUNTY, CITY, HOUR, FATALS, DRUNK_DR, DATE_PARTITION"
SEEDED = ["accident", "vehicle", "person", "distract", "drimpair", "factor", "safetyeq"]


def _tbl(design):
    return "accident_tuned" if design == "after" else "accident"


def _year_count(t, year):
    return run(f"SELECT COUNT(*) AS n FROM {DATASET}.{t} WHERE L_YEAR = @y", [int_param("y", year)])[1][0]["n"]


def insert_year(year, design):
    """Q7: add a release year that is not in the seed."""
    t = _tbl(design)
    before = _year_count(t, year)
    print(f"BEFORE: {before:,} crashes with L_YEAR={year} in {t}")
    if before:
        print("That year is already present; inserting again would duplicate (L_YEAR, ST_CASE) keys.")
        return
    # BigQuery does not enforce primary keys, so this NOT EXISTS guard protects the key.
    sql = (f"INSERT INTO {DATASET}.{t} ({COLS}) SELECT {COLS} FROM {PUBLIC_ACCIDENT} "
           f"WHERE L_YEAR = @y AND NOT EXISTS (SELECT 1 FROM {DATASET}.{t} WHERE L_YEAR = @y)")
    p = [int_param("y", year)]
    print(f"Estimate before running: {db.mb(db.estimate(sql, p))} MB")
    job, _ = run(sql, p)
    print(f"Inserted {job.num_dml_affected_rows} row(s).")
    if not job.num_dml_affected_rows:
        print("The public dataset has no rows for that year (or you already hold it). Either use menu "
              "option n to add a new crash by hand, or seed a shorter range "
              "(FARS_END_YEAR=2017) and insert 2018 as the 'new release'.")
    print(f"AFTER:  {_year_count(t, year):,} crashes with L_YEAR={year} in {t}")
    if design == "after":
        print("accident_summary is now stale (Q1/Q2 read it). Use the refresh option.")


def _crash(t, year, case):
    rows = run(f"SELECT STATE, HOUR, FATALS, is_flagged FROM {DATASET}.{t} "
               "WHERE L_YEAR = @y AND ST_CASE = @c", [int_param("y", year), int_param("c", case)])[1]
    return rows[0] if rows else None


def _q9_for(design, row, year):
    f = queries.Filters(state=row["STATE"], hour_min=row["HOUR"], hour_max=row["HOUR"],
                        year_min=year, year_max=year, design=design)
    sql, params, _ = queries.q9(f)
    return run(sql, params)[1]


def flag(year, case, design, value=True):
    """Q8: flag (or unflag) one crash. A single UPDATE that sets a constant."""
    t = _tbl(design)
    before = _crash(t, year, case)
    if not before:
        print(f"No crash with L_YEAR={year}, ST_CASE={case} in {t}.")
        return
    print(f"BEFORE: STATE={before['STATE']} HOUR={before['HOUR']} FATALS={before['FATALS']} "
          f"is_flagged={before['is_flagged']}")
    print("Q9 count for this crash's state/hour/year:")
    show(_q9_for(design, before, year) if before["HOUR"] is not None else [])
    new = "TRUE" if value else "NULL"
    job, _ = run(f"UPDATE {DATASET}.{t} SET is_flagged = {new} WHERE L_YEAR = @y AND ST_CASE = @c",
                 [int_param("y", year), int_param("c", case)])
    print(f"\n{job.num_dml_affected_rows} row(s) updated "
          f"(processed {db.mb(job.total_bytes_processed)} MB).\n")
    after = _crash(t, year, case)
    print(f"AFTER:  is_flagged={after['is_flagged']}")
    print("Q9 count for this crash's state/hour/year:")
    show(_q9_for(design, after, year) if after["HOUR"] is not None else [])


def refresh_summary():
    text = open(os.path.join(HERE, "tuning.sql"), encoding="utf-8").read()
    stmts = [s.strip() for s in re.sub(r"--[^\n]*", "", text).split(";") if s.strip()]
    sql = next((s for s in stmts if re.search(r"TABLE\s+\S*accident_summary\b", s)), None)
    if not sql:
        print("accident_summary statement not found in tuning.sql (copy tuning.sql next to this file).")
        return
    print(f"Estimate before running: {db.mb(db.estimate(sql))} MB")
    job, _ = run(sql)
    print(f"accident_summary rebuilt (processed {db.mb(job.total_bytes_processed)} MB).")


def status():
    print(f"Project: {db.client().project}  Dataset: {DATASET}\n")
    print("table            | rows")
    print("-----------------+-----------")
    for name in SEEDED + ["accident_tuned", "accident_summary"]:
        if db.table_exists(name):
            t = db.client().get_table(f"{db.client().project}.{DATASET}.{name}")
            print(f"{name:<16} | {t.num_rows or 0:>10,}")
    print()
    for name in ("accident", "accident_tuned"):
        if db.table_exists(name):
            r = run("SELECT COUNTIF(is_flagged IS NOT NULL) AS flagged_rows, "
                    f"COUNTIF(L_YEAR < {START_YEAR} OR L_YEAR > {END_YEAR}) AS rows_outside_seed_years "
                    f"FROM {DATASET}.{name}")[1][0]
            ok = r["flagged_rows"] == 0 and r["rows_outside_seed_years"] == 0
            print(f"{name}: flagged_rows={r['flagged_rows']}, "
                  f"rows_outside_seed_years={r['rows_outside_seed_years']} -> "
                  f"{'seeded state' if ok else 'CHANGED since seed'}")


def reset():
    """Back to the seeded state: drop inserted years, clear flags, rebuild the summary."""
    for t in ("accident", "accident_tuned"):
        if not db.table_exists(t):
            continue
        d, _ = run(f"DELETE FROM {DATASET}.{t} WHERE L_YEAR < @a OR L_YEAR > @b",
                   [int_param("a", START_YEAR), int_param("b", END_YEAR)])
        u, _ = run(f"UPDATE {DATASET}.{t} SET is_flagged = NULL WHERE is_flagged IS NOT NULL")
        print(f"{t}: removed {d.num_dml_affected_rows} inserted row(s), cleared {u.num_dml_affected_rows} flag(s)")
    if db.table_exists("accident_summary"):
        refresh_summary()
    print()
    status()


def insert_crash(year, state, case, hour, fatals, drunk, design):
    """Q7 without the public dataset: add one new crash record by hand.
    The year must be outside the seeded range so that reset can remove it."""
    t = _tbl(design)
    if START_YEAR <= year <= END_YEAR:
        print(f"Use a year outside {START_YEAR}-{END_YEAR}, so that reset can remove the new crash.")
        return
    print(f"BEFORE: {_year_count(t, year):,} crashes with L_YEAR={year} in {t}")
    # BigQuery does not enforce primary keys; NOT EXISTS keeps (L_YEAR, ST_CASE) unique.
    sql = (f"INSERT INTO {DATASET}.{t} (L_YEAR, STATE, ST_CASE, HOUR, FATALS, DRUNK_DR) "
           "SELECT @y, @s, @c, @h, @f, @d FROM (SELECT 1) "
           f"WHERE NOT EXISTS (SELECT 1 FROM {DATASET}.{t} WHERE L_YEAR = @y AND ST_CASE = @c)")
    params = [int_param("y", year), db.value_param("s", state), int_param("c", case),
              int_param("h", hour), int_param("f", fatals), int_param("d", drunk)]
    job, _ = run(sql, params)
    if not job.num_dml_affected_rows:
        print("Nothing inserted: that (L_YEAR, ST_CASE) key already exists.")
        return
    print(f"Inserted {job.num_dml_affected_rows} row(s).")
    print(f"AFTER:  {_year_count(t, year):,} crashes with L_YEAR={year} in {t}")
    if design == "after":
        print("accident_summary is now stale (Q1/Q2 read it). Use the refresh option.")
