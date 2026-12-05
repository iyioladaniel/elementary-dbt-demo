"""Break yesterday's orders the way real sources break.

1. Stop yesterday's load partway through the day: keep only the first ~20% of
   orders and delete the rest (a load that stopped early).
2. Set amount to NULL for what is left (a field stopped arriving).
3. Change the amount column from DOUBLE to VARCHAR (an upstream schema change).

Nothing here breaks a unique, not_null or accepted_values test.
"""
import os
from datetime import datetime, timedelta, timezone

import duckdb


def snapshot(con, day):
    rows, nulls = con.execute(
        "select count(*), count(*) - count(amount) from raw.orders where ordered_at::date = ?",
        [day],
    ).fetchone()
    dtype = con.execute(
        "select data_type from information_schema.columns "
        "where table_schema = 'raw' and table_name = 'orders' and column_name = 'amount'"
    ).fetchone()[0]
    return rows, nulls, dtype


def main() -> None:
    db_path = os.environ.get("SHOP_DB", "shop.duckdb")
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    con = duckdb.connect(db_path)

    before = snapshot(con, yesterday)
    # The load "stops" after the first 20% of the day's orders. That deletes ~80% of rows
    # (volume) and leaves a long gap with no new rows until the end of the day (freshness).
    cutoff = con.execute(
        "select quantile_disc(ordered_at, 0.2) from raw.orders where ordered_at::date = ?", [yesterday]
    ).fetchone()[0]
    con.execute("delete from raw.orders where ordered_at::date = ? and ordered_at > ?", [yesterday, cutoff])
    con.execute("update raw.orders set amount = null where ordered_at::date = ?", [yesterday])
    con.execute("alter table raw.orders alter amount type varchar")
    after = snapshot(con, yesterday)
    con.close()

    print(f"Broke orders for {yesterday} in {db_path}")
    print(f"  load stopped after {cutoff}")
    print(f"  {'':8}{'orders':>8}{'null amount':>13}  amount type")
    print(f"  {'before':8}{before[0]:>8}{before[1]:>13}  {before[2]}")
    print(f"  {'after':8}{after[0]:>8}{after[1]:>13}  {after[2]}")


if __name__ == "__main__":
    main()
