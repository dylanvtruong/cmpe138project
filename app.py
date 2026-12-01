#!/usr/bin/env python3
"""
app.py - interactive menu for the Traffic Safety database.

  export GCP_PROJECT_ID=your-project-id     (PowerShell: $env:GCP_PROJECT_ID = "your-project-id")
  python app.py                  # seeded tables
  python app.py --design after   # tuned tables

Pick a question and the app asks only for what that question needs (a state, a year,
hours of the day). Press Enter to keep the value shown in [brackets].

Files: db.py (BigQuery plumbing), queries.py (one builder per question),
changes.py (insert / flag / reset / status), app.py (this menu).
Copy tuning.sql next to these files if you want the refresh-summary option.
"""
import argparse
import re

import changes
import db
import queries

# What each menu choice asks for.
ASKS = {
    1: ["years"],
    2: ["state", "years"],
    3: ["state", "years"],
    4: ["state", "years"],
    5: ["state", "years"],
    6: ["state", "years"],
    9: ["state", "hours", "years"],
    "l": ["state", "hours", "years"],
}
DEFAULT_STATE = {9: "California"}
DEFAULT_HOURS = {9: (5, 7)}


# ------------------------------------------------------------ prompts

def ask_state(default):
    shown = "any" if default is None else default
    while True:
        raw = input(f"State (name, '?' to list, 'any' for all) [{shown}]: ").strip()
        if not raw:
            return default
        if raw.lower() == "any":
            return None
        states = db.list_states()
        if raw == "?":
            print("  " + ", ".join(map(str, states)) if states else "  (could not load the list)")
            continue
        if not states:
            return raw
        exact = [s for s in states if str(s).lower() == raw.lower()]
        if exact:
            return exact[0]
        starts = [s for s in states if str(s).lower().startswith(raw.lower())]
        if len(starts) == 1:
            return starts[0]
        hint = f" Did you mean: {', '.join(map(str, starts))}?" if starts else " Type ? to list the states."
        print("  Not found." + hint)


def parse_range(text, lo, hi, what):
    nums = [int(x) for x in re.findall(r"\d+", text)]
    if len(nums) not in (1, 2):
        raise ValueError()
    a, b = (nums[0], nums[0]) if len(nums) == 1 else (min(nums), max(nums))
    if a < lo or b > hi:
        raise ValueError(f"{what} must be between {lo} and {hi}")
    return a, b


def ask_range(prompt, default, lo, hi, what, allow_any=False):
    if default is None:
        shown = "any"
    else:
        shown = str(default[0]) if default[0] == default[1] else f"{default[0]}-{default[1]}"
    while True:
        raw = input(f"{prompt} [{shown}]: ").strip()
        if not raw:
            return default
        if allow_any and raw.lower() == "any":
            return None
        try:
            return parse_range(raw, lo, hi, what)
        except ValueError as exc:
            print(f"  {str(exc) or 'Enter one number or a range like 5-7.'}")


def gather(kind, design):
    """Ask only the questions this menu choice needs and return a Filters object."""
    f = queries.Filters(design=design)
    wants = ASKS[kind]
    if "state" in wants:
        f.state = ask_state(DEFAULT_STATE.get(kind))
    if "hours" in wants:
        r = ask_range("Hours of day 0-23 (e.g. 5-7 or 22, 'any')", DEFAULT_HOURS.get(kind),
                      0, 23, "Hours", allow_any=True)
        if r:
            f.hour_min, f.hour_max = r
    if "years" in wants:
        f.year_min, f.year_max = ask_range("Year(s) (e.g. 2015 or 2012-2016)",
                                           (db.START_YEAR, db.END_YEAR), 1975, 2030, "Years")
        if f.year_min < db.START_YEAR or f.year_max > db.END_YEAR:
            print(f"  note: the seed covers {db.START_YEAR}-{db.END_YEAR}; other years only "
                  "return rows if you inserted them.")
    return f


def run_query(sql, params, note=""):
    if note:
        print(note)
    est = db.estimate(sql, params)
    print(f"Estimate before running: {db.mb(est)} MB ({est:,} bytes, dry run)")
    if input("Run it? [Enter = yes, n = skip]: ").strip().lower() == "n":
        return
    job, rows = db.run(sql, params)
    db.show(rows)
    db.report(job, rows)


# ------------------------------------------------------------ menu

def print_menu(design):
    print(f"\n=== Traffic Safety ===  design: {design}")
    for q, (title, _) in queries.QUESTIONS.items():
        print(f"  {q}  {title}   (asks: {', '.join(ASKS[q])})")
    print("  l  list individual crashes   (asks: state, hours, years)")
    print("  7  insert a year from the public dataset    n  add one new crash by hand")
    print("  8  flag a crash    u  unflag a crash")
    print("  d  toggle design (before/after)    s  status    x  refresh summary (after design)")
    print("  r  reset to seeded state    q  quit")


def menu(design):
    while True:
        print_menu(design)
        choice = input("> ").strip().lower()
        try:
            if choice == "q":
                return
            elif choice.isdigit() and int(choice) in queries.QUESTIONS:
                q = int(choice)
                print(f"\nQ{q}: {queries.QUESTIONS[q][0]}")
                run_query(*queries.QUESTIONS[q][1](gather(q, design)))
            elif choice == "l":
                run_query(*queries.crash_list(gather("l", design)))
            elif choice == "7":
                changes.insert_year(int(input("Year to insert (not in the seed, e.g. 2019): ")), design)
            elif choice == "n":
                year = int(input(f"Year (outside {db.START_YEAR}-{db.END_YEAR}, e.g. 2019): "))
                state = None
                while state is None:
                    state = ask_state(None)
                case = int(input("ST_CASE (new, unique for that year) [990001]: ") or 990001)
                hour = ask_range("Hour of day 0-23", (12, 12), 0, 23, "Hour")[0]
                fatals = int(input("Fatalities [1]: ") or 1)
                drunk = int(input("Alcohol-impaired drivers [0]: ") or 0)
                changes.insert_crash(year, state, case, hour, fatals, drunk, design)
            elif choice in ("8", "u"):
                year = int(input("L_YEAR: "))
                case = int(input("ST_CASE: "))
                changes.flag(year, case, design, value=(choice == "8"))
            elif choice == "d":
                design = "after" if design == "before" else "before"
                if design == "after" and not db.table_exists("accident_tuned"):
                    print("Tuned tables not found (run: python measure.py tuning tuning.sql). Back to 'before'.")
                    design = "before"
            elif choice == "s":
                changes.status()
            elif choice == "x":
                changes.refresh_summary()
            elif choice == "r":
                changes.reset()
            else:
                print("Unknown choice.")
        except (ValueError, TypeError):
            print("That input could not be read; try again.")
        except Exception as exc:  # keep the menu alive during a demo
            print(f"Error: {exc}")


def main():
    p = argparse.ArgumentParser(description="Traffic Safety database menu.")
    p.add_argument("--design", choices=["before", "after"], default="before")
    menu(p.parse_args().design)


if __name__ == "__main__":
    main()
