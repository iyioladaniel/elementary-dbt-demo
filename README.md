# elementary-dbt-demo

A small dbt project that shows what ordinary dbt tests miss and Elementary catches.
We break yesterday's data the way real sources break. Every dbt test stays green, and Elementary raises warnings.

Demo for the dbt Lagos meetup talk "Trusting your dbt pipelines: data observability with Elementary".
It runs on a laptop or in GitHub Actions with dbt, DuckDB and Elementary OSS. There is no cloud warehouse and no Docker. All the data is fake.

## Quickstart

You need Python. This demo was tested with Python 3.12.

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python demo.py all
```

Then open `report/report-after.html` in a browser. It is a single static file and works offline.
`report/report-before.html` is the same report before the data was broken.

The first run downloads the Elementary dbt package and needs internet access. After that, everything runs offline.

## What `python demo.py all` does

| Step | Command | What happens |
| --- | --- | --- |
| 1 | `reset` | Deletes `shop.duckdb`, `target/` and `report/` so every run starts clean. |
| 2 | `setup` | `dbt deps`, then `dbt run --select elementary` to create Elementary's tables. |
| 3 | `baseline` | Generates 120 days of fake orders ending yesterday, then runs `dbt build`. Everything passes. |
| 4 | `report` | `edr report` writes `report/index.html`, saved as `report-before.html`. |
| 5 | `break` | Breaks yesterday's orders, then runs `dbt build` again. |
| 6 | `report` | `edr report` again, saved as `report-after.html`. |

You can run each step on its own, for example `python demo.py break`.

### How yesterday's data is broken

`scripts/break_data.py` does three things to yesterday's orders only:

1. Stops the load partway through the day: only the first ~20% of orders (up to about 05:00) arrive, and the rest are missing.
2. Sets `amount` to NULL on the rest, as if a field stopped arriving.
3. Changes the `amount` column from DOUBLE to VARCHAR, as if someone changed the source table.

## Expected result

| Run | dbt build | Ordinary dbt tests | Elementary warnings |
| --- | --- | --- | --- |
| Baseline | `PASS=13 WARN=0` | 5 of 5 pass | 0 |
| After the break | `PASS=9 WARN=4` | 5 of 5 still pass | 4 |

`TOTAL=13` counts 2 models, 9 tests (5 ordinary dbt tests and 4 Elementary tests) and 2 Elementary hooks (on-run-start and on-run-end).

The 4 warnings after the break:

- `volume_anomalies`: about 80% of yesterday's orders are missing
- `freshness_anomalies`: no new orders after about 05:00
- `column_anomalies` (`null_count` on `amount`): every amount yesterday is NULL
- `schema_changes_from_baseline`: `amount` changed from DOUBLE to VARCHAR

All 5 ordinary dbt tests still pass: `unique` and `not_null` on `order_id`, `accepted_values` on `status`, and `unique` and `not_null` on `fct_daily_revenue.order_date`.

## What each Elementary test catches

The four tests are on the source table `raw.orders` in `models/staging/sources.yml`. The DAMA column names the data quality dimension each one covers.

| Test | What it checks | What it catches here | DAMA dimension |
| --- | --- | --- | --- |
| `volume_anomalies` | Row count per day compared with the same weekday in past weeks | 80% of yesterday's orders are missing | Completeness |
| `freshness_anomalies` | How long data goes without new rows, compared with past days | No new orders after about 05:00, a much longer gap than usual | Timeliness |
| `schema_changes_from_baseline` | Column names and types against the `data_type` declared in the YAML | `amount` changed from DOUBLE to VARCHAR | Validity |
| `column_anomalies` with `null_count` | Number of NULLs in a column per day, compared with past days | Every `amount` yesterday is NULL | Completeness |

All four are set to `severity: warn`, so they flag a problem without stopping the pipeline.

## Why the dbt tests stay green

The ordinary dbt tests check rules about each row: `order_id` is unique and never NULL, and `status` is one of four values. The broken data still follows every one of those rules. The surviving orders have unique IDs, and their status values are valid. `stg_orders` uses `try_cast`, so the text column does not make dbt fail either. Nothing in a row-level rule says "yesterday should have about 300 orders" or "amount was never NULL before". Elementary learns those expectations from the table's own history and warns when today looks different.

## Gotchas we hit

- **SHOP_DB must be an absolute path.** `edr` runs its own internal dbt project from a different folder. If the DuckDB path in `profiles.yml` is relative, `edr` quietly opens a new, empty database and the report is blank. `demo.py` sets `SHOP_DB` to the absolute path of `shop.duckdb`.
- **Create the report folder first.** `edr report --file-path report/index.html` does not create `report/`. `demo.py` creates it before running `edr`.
- **Seasonality needs more history.** With `seasonality: day_of_week`, Elementary compares Monday with past Mondays, so it multiplies its default 14-day training window by 7. That needs about 98 days of history. The demo generates 120.
- **edr may pick the wrong dbt.** If a dbt v2 (Fusion) binary is installed, for example at `~/.local/bin/dbt`, `edr` 0.26 uses it instead of the dbt-core in your virtualenv. Fusion's DuckDB driver then fails to open a file written by DuckDB 2.x ("Trying to read a database file with version number 999"). `demo.py` sets `DBT_RUNNER_METHOD=api` so `edr` always uses dbt-core.
- **Pin both versions and keep them equal.** The Elementary dbt package (`packages.yml`) and the `edr` CLI (`elementary-data` in `requirements.txt`) are both pinned to 0.26.1. If they drift apart, the CLI can expect tables or columns the package didn't create.

Other settings in this repo:

- `profiles.yml` lives in the repo root, and `demo.py` sets `DBT_PROFILES_DIR` to point at it.
- `demo.py` sets `DO_NOT_TRACK=1` to turn off anonymous usage tracking.
- `dbt_project.yml` turns on `require_generic_test_arguments_property`, so every test uses the newer `arguments:` / `config:` layout.

## Run it in GitHub Actions

`.github/workflows/demo.yml` runs on every push to `main` and when you start it by hand from the Actions tab. It:

1. installs the requirements;
2. runs `python demo.py all`;
3. uploads `report/` as a build artifact;
4. publishes the reports to GitHub Pages:
   - `index.html` is the report after the break;
   - `report-before.html` is the report before it.

To turn on Pages, go to **Settings → Pages** and set **Source** to **GitHub Actions**. Do this before the first run, or the deploy step fails.

## Project layout

```text
demo.py                        runner: setup | baseline | break | report | all | reset
scripts/generate_data.py       120 days of fake orders, ending yesterday
scripts/break_data.py          breaks yesterday's orders
models/staging/sources.yml     raw.orders with dbt and Elementary tests
models/staging/stg_orders.sql
models/marts/fct_daily_revenue.sql
models/marts/marts.yml
profiles.yml                   DuckDB, path from SHOP_DB
```

## Links

- [Elementary docs](https://docs.elementary-data.com/)
- [Elementary OSS introduction](https://docs.elementary-data.com/oss/oss-introduction)
- [Elementary Cloud vs OSS](https://docs.elementary-data.com/cloud/cloud-vs-oss)
- The tests used here:
  - [volume anomalies](https://docs.elementary-data.com/data-tests/anomaly-detection-tests/volume-anomalies)
  - [freshness anomalies](https://docs.elementary-data.com/data-tests/anomaly-detection-tests/freshness-anomalies)
  - [column anomalies](https://docs.elementary-data.com/data-tests/anomaly-detection-tests/column-anomalies)
  - [schema changes from baseline](https://docs.elementary-data.com/data-tests/schema-tests/schema-changes-from-baseline)
