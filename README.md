# CMPE 138 Traffic Safety Project

## What the Application Is

This application uses real traffic-safety data from the BigQuery public dataset:

`bigquery-public-data.dataflix_traffic_safety`

The dataset includes details on fatal crashes, road conditions, and vehicle types categorized by state, year, and roadway.

The project copies selected traffic-safety data into a BigQuery dataset named `cmpe138_project` for analysis.

## System Diagram

To come.

## What to Install

Install the Google Cloud BigQuery Python client:

```powershell
pip install google-cloud-bigquery
```

Install the Google Cloud CLI separately if it is not already installed.

## How to Sign In

Sign in with Google Application Default Credentials:

```powershell
gcloud auth application-default login
```

## How to Set the Project ID

Set the Google Cloud project:

```powershell
gcloud config set project YOUR_PROJECT_ID
```

For the current project:

```powershell
gcloud config set project cmpe138-fa26
```

Verify the active project:

```powershell
gcloud config get-value project
```

## How to Seed

The seed script copies selected FARS traffic-safety data into the
`cmpe138_project` dataset. By default, it loads data from 2010 through 2018 and caps each copy operation at 150,000,000 bytes billed. For Phase 2, we loaded data from 2000 through 2018 and raised the cap to 300,000,000 bytes per copy operation. The Phase 2 seed contained 4,725,767 rows in total.

The script loads seven related tables:

```text
accident
vehicle
person
distract
drimpair
factor
safetyeq
```

The source dataset is:

```text
bigquery-public-data.dataflix_traffic_safety
```

The destination dataset is:

```text
cmpe138-fa26.cmpe138_project
```

The seed selects only the columns needed by the project questions. It performs
dry-run byte estimates, applies the configured MAX_BYTES_BILLED limit to each table copy,
asks for confirmation before replacing the destination tables, declares
non-enforced primary and foreign keys, and prints duplicate-key counts.

Seed command:

```powershell
$env:GCP_PROJECT_ID = "cmpe138-fa26"
$env:FARS_START_YEAR = "2000"
$env:FARS_END_YEAR = "2018"
$env:MAX_BYTES_BILLED = "300000000"
python seed.py
```

Seed output:

```text
Copy all seven data tables and replace all tables? [y/N]: y

Adding non-enforced primary and foreign keys...
Seed completed.
Created table: cmpe138-fa26.cmpe138_project.accident
Accident row count: 664,739
Created table: cmpe138-fa26.cmpe138_project.vehicle
Vehicle row count: 1,002,749
Created table: cmpe138-fa26.cmpe138_project.person
Person row count: 1,686,304
Created table: cmpe138-fa26.cmpe138_project.distract
Distract row count: 436,464
Created table: cmpe138-fa26.cmpe138_project.drimpair
Drimpair row count: 437,770
Created table: cmpe138-fa26.cmpe138_project.factor
Factor row count: 436,643
Created table: cmpe138-fa26.cmpe138_project.safetyeq
Safetyeq row count: 61,098

Duplicate-key checks:
accident: duplicate groups=0, extra duplicate rows=0
vehicle: duplicate groups=0, extra duplicate rows=0
person: duplicate groups=0, extra duplicate rows=0
distract: duplicate groups=0, extra duplicate rows=0
drimpair: duplicate groups=0, extra duplicate rows=0
factor: duplicate groups=0, extra duplicate rows=0
safetyeq: duplicate groups=133, extra duplicate rows=159
```

The `safetyeq` duplicate rows are retained and reported because the source
contains multiple distinct equipment records for some non-motorists. The Phase 2 seed loaded 4,725,767 rows across seven tables. Rerunning the
seed replaces the contents of all seven destination tables using
`WRITE_TRUNCATE`.

## How to Run the Workload

`workload.sql` contains all nine baseline statements. `tuning.sql` creates
the tuned tables, and `workload_after.sql` contains all nine tuned
statements. `measure.py` runs each workload statement three times with
cached results disabled and reports the median elapsed time.

> Fix Q7 in both workload files before running it manually or running
> the full benchmark on a 2000–2018 seed. Its current cleanup deletes
> all 2009 crash rows from the target table, including seeded rows.

Run each statement separately in BigQuery. Before running a statement:

1. Open **Query settings**.
2. Set the processing location to `US`.
3. Clear **Use cached results**.
4. Set a suitable maximum bytes billed limit.
5. Run the query and record the estimated bytes, actual bytes processed, bytes billed and
   elapsed time.

- Question 1 reports fatal crashes and total fatalities by state and year.
- Question 2 reports alcohol-involved fatal-crash percentages by state and year.
- Question 3 reports driver-impairment categories, crash counts, and fatalities
by state and year.
- Question 4 reports total crashes, distracted driving crashes, and fatalities by time of day and year.
- Question 5 compares distracted-driving and impaired-driving counts and percentages by vehicle type and state.
- Question 6 reports injury severity among occupants based on reported safety equipment use across states.
- Question 7 tests inserting historical crash records.
- Question 8 tests updating a crash flag.
- Question 9 looks up historical crashes by state, hour, and year and excludes flagged records.

### (Phase 3)

A command-line application on top of a BigQuery copy of FARS (Fatality Analysis Reporting System)
crash data. It answers the questions from our proposal, makes two changes to the data through its
own interface (flag a crash, insert a new release year), and can put the data back to the seeded state.
Nothing is deployed: everything runs from a laptop against our own BigQuery project.

### What the application is

`app.py` is an interactive menu. Pick a question and it asks only for what that question needs
(a state, years, hours of the day), prints the dry-run estimate of how many bytes the query will
read, waits for Enter, then runs it and shows the result.

| Menu choice | What it does |
|---|---|
| 1 | Which states had the most fatal crashes, and how trends vary over time |
| 2 | Share of fatal crashes with an alcohol-impaired driver |
| 3 | Impairment categories with the most fatalities, by state and year |
| 4 | Time of day and distracted-driving crashes |
| 5 | Vehicle type vs. distracted or impaired driving |
| 6 | Safety equipment vs. fatal or severe injuries |
| 9 | Historical fatal-crash pattern for a state and hours of travel |
| `l` | List individual crashes matching a state, hours and years |
| 7 | **Change:** insert a new release year (a year not in the seed) |
| 8 / `u` | **Change:** flag / unflag a crash so Q9 excludes it |
| `d` | Switch between the seeded tables and the tuned tables |
| `s` | Status: row count of every table and a seeded-state check |
| `r` | **Reset** the data to the seeded state |

## System diagram
## System diagram

```
User -> app.py (menu)
          |-> queries.py (one builder per question) ---\
          |-> changes.py (insert, flag, reset, status) -+-> db.py -> BigQuery: cmpe138_project
                                                                       ^        ^
seed.py -- copies 2000-2018 from public dataset -----------------------+        |
measure.py tuning (tuning.sql) -- builds tuned tables --------------------------+
measure.py workload -- runs workload.sql / workload_after.sql -> results_*.csv
```

## What to install

1. Python 3.9 or newer.
2. The Google Cloud CLI (`gcloud`): https://cloud.google.com/sdk/docs/install
3. The BigQuery client library:
   ```
   pip install google-cloud-bigquery
   ```
4. A Google Cloud project with BigQuery enabled (we use our own project; nothing is shared).

## How to sign in

```
gcloud auth application-default login
```

A browser window opens; sign in with the Google account that owns the project. No keys or
credentials are stored in this repository.

## How to set the project id

Use the id of your own Google Cloud project.

- PowerShell: `$env:GCP_PROJECT_ID = "your-project-id"`
- Mac / Linux: `export GCP_PROJECT_ID=your-project-id`

On Windows, use `py` instead of `python` if `python` is not found.

Optional settings (defaults shown): `FARS_START_YEAR=2000`, `FARS_END_YEAR=2018`.
Set these the same way in every terminal that runs the seed, the app or `measure.py`,
because reset treats years outside this range as "inserted" rows.

## How to seed

```
python seed.py
```

This creates the dataset if needed, copies the seven tables for 2000-2018 from the public dataset
(replacing existing copies), adds the `is_flagged` column, declares the (not enforced) keys, and
ends by printing every table's row count and a duplicate-key check. It asks `y/N` before it
replaces anything and shows the estimated bytes first.

Then build the tuned tables (one time):

```
python measure.py tuning tuning.sql tuning
```

This runs each statement in `tuning.sql` once (`CREATE OR REPLACE TABLE ...`), prints the
one-time rebuild cost (bytes processed and time) for each, and saves `results_tuning.csv`.

## How to run the workload

```
python measure.py workload workload.sql before
python measure.py workload workload_after.sql after
```

For each question it prints the dry-run estimate, runs the query three times with the cache off,
and reports bytes processed, bytes billed and median time. Questions 7 and 8 change data, so the
script runs the undo statement from the file after each run. Results are saved to
`results_before.csv` and `results_after.csv`.

## How to start the application

```
python app.py
```

Use `python app.py --design after` to start on the tuned tables. Press `s` first to confirm the
connection and see the row counts.

## How to reset

- In the app, press `r`: removes inserted years, clears every flag, rebuilds `accident_summary`,
  then prints the row-count status.
- From scratch: `python seed.py`, then `python measure.py tuning tuning.sql tuning` to rebuild the
  tuned copies.

## Files

| File | Purpose |
|---|---|
| `app.py` | Interactive menu |
| `queries.py` | One query builder per question; values are passed as query parameters |
| `changes.py` | Insert a year, flag a crash, reset, status |
| `db.py` | BigQuery client, dry-run estimate, run, print |
| `seed.py` | Copies the data into our dataset and checks keys |
| `tuning.sql` | Builds the tuned tables (Phase 2 changes) |
| `measure.py` | Measures the workload and the tuning rebuild |
| `workload.sql`, `workload_after.sql` | The nine questions on the seeded and tuned tables |
