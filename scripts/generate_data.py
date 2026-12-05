"""Create raw.orders: 120 days of fake shop orders, ending yesterday (UTC).

Weekdays get about 300 orders and weekend days about 180, each +/- 5%.
Elementary's day_of_week seasonality multiplies its 14-day training window
by 7, so the volume test needs at least ~98 days of history. We keep 120.
"""
import csv
import os
import random
import tempfile
from datetime import datetime, timedelta, timezone

import duckdb

DAYS = 120
STATUSES = ["placed", "shipped", "completed", "returned"]
STATUS_WEIGHTS = [10, 20, 62, 8]


def main() -> None:
    random.seed(42)
    db_path = os.environ.get("SHOP_DB", "shop.duckdb")
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    first_day = yesterday - timedelta(days=DAYS - 1)

    rows = []
    order_id = 1
    for offset in range(DAYS):
        day = first_day + timedelta(days=offset)
        base = 180 if day.weekday() >= 5 else 300
        n_orders = round(base * random.uniform(0.95, 1.05))
        midnight = datetime(day.year, day.month, day.day)
        seconds = sorted(random.randrange(86_400) for _ in range(n_orders))
        for s in seconds:
            rows.append((
                order_id,
                random.randint(1, 5_000),
                (midnight + timedelta(seconds=s)).strftime("%Y-%m-%d %H:%M:%S"),
                round(random.uniform(5, 250), 2),
                random.choices(STATUSES, STATUS_WEIGHTS)[0],
            ))
            order_id += 1

    with tempfile.TemporaryDirectory() as tmp:
        csv_path = os.path.join(tmp, "orders.csv")
        with open(csv_path, "w", newline="") as f:
            csv.writer(f).writerows(rows)
        con = duckdb.connect(db_path)
        con.execute("create schema if not exists raw")
        con.execute("drop table if exists raw.orders")
        con.execute("""
            create table raw.orders (
                order_id integer,
                customer_id integer,
                ordered_at timestamp,
                amount double,
                status varchar
            )
        """)
        con.execute("insert into raw.orders select * from read_csv(?, header = false, "
                    "columns = {'order_id': 'INTEGER', 'customer_id': 'INTEGER', "
                    "'ordered_at': 'TIMESTAMP', 'amount': 'DOUBLE', 'status': 'VARCHAR'})",
                    [csv_path])
        total, lo, hi = con.execute(
            "select count(*), min(ordered_at)::date, max(ordered_at)::date from raw.orders"
        ).fetchone()
        con.close()

    print(f"raw.orders: {total} orders from {lo} to {hi} in {db_path}")


if __name__ == "__main__":
    main()
