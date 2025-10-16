"""
aggregate.py
------------
Mongo-first aggregation for daily summaries, persisted to Azure SQL.

Computes per day:
- total_orders
- total_revenue
- most_popular_pizza (by quantity across all orders)
- total_driver_commission (sum(total_dollars * commission_rate))
"""

from __future__ import annotations
from db import mongo, sql_conn


def generate_daily_summary() -> int:
    """
    Run aggregation in MongoDB (Cosmos) and upsert rows into Azure SQL.
    Returns the number of daily rows written.
    """
    db = mongo()

    pipeline = [
        {"$project": {
            "order_date": 1,
            "total_dollars": 1,
            "commission_rate": 1,
            "items": 1
        }},
        {"$group": {
            "_id": "$order_date",
            "total_orders": {"$sum": 1},
            "total_revenue": {"$sum": "$total_dollars"},
            "total_driver_commission": {
                "$sum": { "$multiply": ["$total_dollars", "$commission_rate"] }
            },
            "items_all": {"$push": "$items"}
        }},
        {"$project": {
            "total_orders": 1,
            "total_revenue": 1,
            "total_driver_commission": 1,
            "items_flat": {
                "$reduce": {
                    "input": "$items_all",
                    "initialValue": [],
                    "in": { "$concatArrays": ["$$value", "$$this"] }
                }
            }
        }},
        {"$unwind": "$items_flat"},
        {"$project": {
            "total_orders": 1,
            "total_revenue": 1,
            "total_driver_commission": 1,
            "sku": { "$arrayElemAt": [ { "$split": ["$items_flat", ":"] }, 0 ] },
            "qty_str": { "$arrayElemAt": [ { "$split": ["$items_flat", ":"] }, 1 ] },
            "_id": 1
        }},
        {"$addFields": {
            "qty": {
                "$cond": [
                    { "$gt": [{ "$strLenCP": { "$ifNull": ["$qty_str", ""] } }, 0] },
                    { "$toDouble": "$qty_str" },
                    1.0
                ]
            }
        }},
        {"$group": {
            "_id": { "date": "$_id", "sku": "$sku" },
            "qty_sum": { "$sum": "$qty" },
            "totals": { "$first": {
                "total_orders": "$total_orders",
                "total_revenue": "$total_revenue",
                "total_driver_commission": "$total_driver_commission"
            }}
        }},
        {"$sort": { "qty_sum": -1 }},
        {"$group": {
            "_id": "$_id.date",
            "most_popular_pizza": { "$first": "$_id.sku" },
            "qty_sum": { "$first": "$qty_sum" },
            "totals": { "$first": "$totals" }
        }},
        {"$project": {
            "_id": 0,
            "date": "$_id",
            "total_orders": "$totals.total_orders",
            "total_revenue": { "$round": [ "$totals.total_revenue", 2 ] },
            "most_popular_pizza": 1,
            "total_driver_commission": { "$round": [ "$totals.total_driver_commission", 2 ] }
        }},
        {"$sort": {"date": 1}}
    ]

    results = list(db.orders.aggregate(pipeline))

    conn = sql_conn()
    cur = conn.cursor()
    for r in results:
        cur.execute("""
            MERGE daily_summary AS tgt
            USING (SELECT ? AS date) AS src
            ON (tgt.date = src.date)
            WHEN MATCHED THEN UPDATE SET
              total_orders = ?,
              total_revenue = ?,
              most_popular_pizza = ?,
              total_driver_commission = ?
            WHEN NOT MATCHED THEN INSERT
              (date, total_orders, total_revenue, most_popular_pizza, total_driver_commission)
              VALUES (?, ?, ?, ?, ?);
        """, (
            r["date"], int(r["total_orders"]), float(r["total_revenue"]),
            r["most_popular_pizza"], float(r["total_driver_commission"]),
            r["date"], int(r["total_orders"]), float(r["total_revenue"]),
            r["most_popular_pizza"], float(r["total_driver_commission"]),
        ))
    conn.commit()
    conn.close()
    return len(results)


if __name__ == "__main__":
    n = generate_daily_summary()
    print(f"[ok] daily summaries written: {n}")
