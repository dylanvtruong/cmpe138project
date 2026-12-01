"""db.py - BigQuery plumbing only: client, dry-run estimate, run, print."""
import os
import time

from google.api_core.exceptions import BadRequest, NotFound
from google.cloud import bigquery

PROJECT_ID = os.environ.get("GCP_PROJECT_ID")
DATASET = "cmpe138_project"
START_YEAR = int(os.environ.get("FARS_START_YEAR", "2000"))
END_YEAR = int(os.environ.get("FARS_END_YEAR", "2018"))
MAX_BYTES_BILLED = 1_000_000_000  # safety cap per query (1 GB)

_client = None


def client():
    global _client
    if _client is None:
        try:
            _client = bigquery.Client(project=PROJECT_ID, location="US")
        except Exception as exc:
            raise SystemExit(
                f"Could not create a BigQuery client: {exc}\n"
                "Sign in:  gcloud auth application-default login\n"
                "Then set GCP_PROJECT_ID to your project id."
            )
    return _client


def table_exists(name):
    try:
        client().get_table(f"{client().project}.{DATASET}.{name}")
        return True
    except NotFound:
        return False


def int_param(name, value):
    return bigquery.ScalarQueryParameter(name, "INT64", int(value))


def value_param(name, value):
    """STATE may be text ('California') or a numeric code, depending on the schema."""
    if isinstance(value, int) or (isinstance(value, str) and value.isdigit()):
        return bigquery.ScalarQueryParameter(name, "INT64", int(value))
    return bigquery.ScalarQueryParameter(name, "STRING", str(value))


def estimate(sql, params=None):
    cfg = bigquery.QueryJobConfig(dry_run=True, use_query_cache=False, query_parameters=params or [])
    return client().query(sql, job_config=cfg).total_bytes_processed


def run(sql, params=None):
    """Run with the cache off. Retries on a concurrent-update conflict."""
    cfg = bigquery.QueryJobConfig(
        use_query_cache=False, query_parameters=params or [], maximum_bytes_billed=MAX_BYTES_BILLED
    )
    for attempt in range(3):
        try:
            job = client().query(sql, job_config=cfg)
            return job, list(job.result())
        except BadRequest as exc:
            if "serialize" in str(exc).lower() and attempt < 2:
                print("  conflict with a concurrent update; retrying...")
                time.sleep(2 ** attempt)
                continue
            raise


def mb(n):
    return round((n or 0) / 1_000_000, 2)


def show(rows, limit=25):
    if not rows:
        print("(no rows)")
        return
    cols = list(rows[0].keys())
    data = [["" if r[c] is None else str(r[c]) for c in cols] for r in rows[:limit]]
    widths = [max(len(c), *(len(d[i]) for d in data)) for i, c in enumerate(cols)]
    print(" | ".join(c.ljust(w) for c, w in zip(cols, widths)))
    print("-+-".join("-" * w for w in widths))
    for d in data:
        print(" | ".join(v.ljust(w) for v, w in zip(d, widths)))
    if len(rows) > limit:
        print(f"... {len(rows) - limit} more rows not shown")


def report(job, rows):
    secs = (job.ended - job.started).total_seconds() if job.ended and job.started else 0
    print(f"{len(rows)} rows | processed {mb(job.total_bytes_processed)} MB | {secs:.2f} s")


_states = None


def list_states():
    """Distinct STATE values in the seeded accident table (cached; a tiny query)."""
    global _states
    if _states is None:
        try:
            _, rows = run(f"SELECT DISTINCT STATE FROM {DATASET}.accident "
                          "WHERE STATE IS NOT NULL ORDER BY STATE")
            _states = [r["STATE"] for r in rows]
        except Exception:
            _states = []
    return _states
