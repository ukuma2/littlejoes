"""
seed_data.py
------------
Initialises and seeds the hybrid datastore for Little Joe's.

- MongoDB (Cosmos API) - stores operational data:
  customers, menu items, drivers, and orders.
- Azure SQL Database - stores analytical summaries
  (this script creates the 'daily_summary' table, empty).

This file is used during initial setup and testing.
It loads data from CSV files located in /data and
creates necessary indexes for query optimisation.
"""
import sys
import csv
import os
from datetime import datetime
from typing import List, Dict, Any
import pyodbc
from dotenv import load_dotenv
from pymongo import MongoClient, ASCENDING

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from orders import price_from_menu, persist_order_dockets

# ---------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------
load_dotenv()

# Data and connection settings
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
MONGO_URI = os.getenv("MONGO_URI")
MONGO_DB = os.getenv("MONGO_DB", "littlejoes")

# Build Azure SQL connection string from individual .env variables
SQL_SERVER = os.getenv("SQL_SERVER")
SQL_DATABASE = os.getenv("SQL_DATABASE")
SQL_UID = os.getenv("SQL_UID")
SQL_PWD = os.getenv("SQL_PWD")

AZURE_SQL_CONN = (
    "Driver={ODBC Driver 18 for SQL Server};"
    f"Server={SQL_SERVER};"
    f"Database={SQL_DATABASE};"
    f"Uid={SQL_UID};"
    f"Pwd={SQL_PWD};"
    "Encrypt=yes;"
    "TrustServerCertificate=no;"
)
# Establish MongoDB client
client = MongoClient(MONGO_URI)
mdb = client[MONGO_DB]

# ---------------------------------------------------------------------
# HELPER FUNCTIONS
# ---------------------------------------------------------------------
def _to_bool(value: str) -> bool:
    """Convert common truthy string values to boolean."""
    return str(value).strip().lower() in {"true", "1", "yes", "y"}

def _to_float(value: str) -> float:
    """Convert numeric string to float."""
    return float(str(value).strip())

def _to_datetime(value: str) -> datetime:
    """Convert ISO-like string to datetime object (handles 'Z' suffix)."""
    return datetime.fromisoformat(value.replace("Z", "").strip())

def _load_csv(name: str) -> list[dict]:
    """
    Read CSV with BOM-safe UTF-8, tolerate extra commas and blank lines,
    normalise headers to lowercase, and coerce None -> "" for cells.
    """
    path = os.path.join(DATA_DIR, name)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Missing CSV file: {path}")

    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(
            f,
            restval="",              # cells missing in a row become ""
            skipinitialspace=True    # trims spaces after commas
        )

        # Normalise headers; protect against None headers from trailing commas
        if not reader.fieldnames:
            raise ValueError(f"{name}: no headers found")
        clean_headers = []
        for h in reader.fieldnames:
            if h is None:
                # header created by a trailing comma -> ignore this column
                clean_headers.append("")
            else:
                clean_headers.append(h.strip().lower())
        reader.fieldnames = clean_headers  # apply normalised headers

        rows: list[dict] = []
        for raw in reader:
            cleaned: dict = {}
            all_empty = True
            for k, v in raw.items():
                if not k:         # skip columns from stray trailing commas
                    continue
                ks = k.strip().lower()
                vs = "" if v is None else str(v).strip()
                if vs != "":
                    all_empty = False
                cleaned[ks] = vs
            if not all_empty:     # skip blank lines
                rows.append(cleaned)
        return rows

# ---------------------------------------------------------------------
# DATA LOADING FUNCTIONS
# ---------------------------------------------------------------------
def load_menu() -> None:
    """Load menu items into MongoDB."""
    docs = [{
        "sku": r["sku"],
        "name": r["name"],
        "category": r["category"],
        "price_dollars": _to_float(r["price_dollars"]),
        "is_active": _to_bool(r["is_active"])
    } for r in _load_csv("menu_dollars.csv")]

    mdb.menu.delete_many({})
    mdb.menu.insert_many(docs)
    print(f"[ok] menu: {len(docs)} records loaded")


def load_customers() -> None:
    rows = _load_csv("customers.csv")
    docs = []
    for r in rows:
        pc = r.get("postcode", "")
        try:
            pc_int = int(pc)
        except ValueError:
            pc_int = 0
        docs.append({
            "id": r.get("id", ""),
            "name": r.get("name", ""),
            "phone": r.get("phone", ""),
            "street": r.get("street", ""),
            "suburb": r.get("suburb", ""),
            "postcode": pc_int,
        })
    mdb.customers.delete_many({})
    if docs:
        mdb.customers.insert_many(docs)
    print(f"[ok] customers: {len(docs)} records loaded")


def load_drivers() -> None:
    """Load driver data into MongoDB."""
    docs = []
    for r in _load_csv("drivers.csv"):
        suburbs = [s.strip() for s in r["suburbs"].split("|") if s.strip()]
        docs.append({
            "id": r["id"],
            "name": r["name"],
            "suburbs": suburbs,
            "commission_rate": _to_float(r["commission_rate"]),
            "active": _to_bool(r["active"])
        })
    mdb.drivers.delete_many({})
    mdb.drivers.insert_many(docs)
    print(f"[ok] drivers: {len(docs)} records loaded")


def load_orders() -> None:
    """Load order data into MongoDB."""
    docs = []
    for r in _load_csv("orders_min_dollars.csv"):
        items_tokens = [s.strip() for s in r["items"].split("|") if s.strip()]
        _, line_items = price_from_menu(items_tokens)
        doc = {
            "id": r["id"],
            "order_date": r["order_date"],
            "created_at": _to_datetime(r["created_at"]),
            "customer_id": r["customer_id"],
            "customer_name": r["customer_name"],
            "customer_phone": r["customer_phone"],
            "customer_address": r["customer_address"],
            "customer_suburb": r["customer_suburb"],
            "items": items_tokens,
            "line_items": line_items,
            "subtotal_dollars": _to_float(r["subtotal_dollars"]),
            "delivery_fee_dollars": _to_float(r["delivery_fee_dollars"]),
            "total_dollars": _to_float(r["total_dollars"]),
            "driver_id": r["driver_id"],
            "driver_name": r["driver_name"],
            "commission_rate": _to_float(r["commission_rate"]),
            "status": r["status"],
            "payment_method": r["payment_method"]
        }
        docs.append(doc)
    mdb.orders.delete_many({})
    mdb.orders.insert_many(docs)
    for d in docs:
        persist_order_dockets(d, db=mdb)
    print(f"[ok] orders: {len(docs)} records loaded")

# ---------------------------------------------------------------------
# INDEX CREATION
# ---------------------------------------------------------------------
def ensure_indexes() -> None:
    def safe_create(coll, keys, **kwargs):
        try:
            existing = coll.index_information()
        except Exception:
            existing = {}
        if any(info.get("key") == list(keys) for info in existing.values()):
            return
        try:
            coll.create_index(keys, **kwargs)
        except OperationFailure as e:
            msg = str(e)
            if (
                "already exists with different options" in msg
                or "IndexOptionsConflict" in msg
                or "order-by item is excluded" in msg
            ):
                print(f"[warn] skipping index {keys!r}: {msg.splitlines()[0]}")
                return
            raise

    # customers
    safe_create(mdb.customers, [("id", ASCENDING)])
    safe_create(mdb.customers, [("name", ASCENDING)])

    # menu
    safe_create(mdb.menu, [("sku", ASCENDING)])
    safe_create(mdb.menu, [("name", ASCENDING)])
    safe_create(mdb.menu, [("is_active", ASCENDING), ("name", ASCENDING)])

    # orders (aggregation + lookups)
    safe_create(mdb.orders, [("order_date", ASCENDING)])
    safe_create(mdb.orders, [("created_at", ASCENDING)])
    safe_create(mdb.orders, [("customer_id", ASCENDING)])
    safe_create(mdb.orders, [("driver_id", ASCENDING)])
    safe_create(mdb.order_dockets, [("order_id", ASCENDING), ("doc_type", ASCENDING)], unique=True)
    print("[ok] indexes created")
# ---------------------------------------------------------------------
# INITIALISE AZURE SQL
# ---------------------------------------------------------------------
def init_azure_sql() -> None:
    """Create the daily_summary table in Azure SQL if it does not exist."""
    conn = pyodbc.connect(AZURE_SQL_CONN)
    cur = conn.cursor()
    cur.execute("""
        IF NOT EXISTS (
            SELECT * FROM sysobjects 
            WHERE name='daily_summary' AND xtype='U'
        )
        CREATE TABLE daily_summary (
            date NVARCHAR(20) PRIMARY KEY,
            total_orders INT,
            total_revenue DECIMAL(10,2),
            most_popular_pizza NVARCHAR(100),
            total_driver_commission DECIMAL(10,2)
        )
    """)
    conn.commit()
    conn.close()
    print("[ok] Azure SQL: daily_summary table initialised")

# ---------------------------------------------------------------------
# MAIN FUNCTION
# ---------------------------------------------------------------------
def main() -> None:
    """Execute all seeding steps for both databases."""
    print("=== Seeding Little Joe's Hybrid Datastore (Azure) ===")

    # 1. clear and prepare indexes first
    ensure_indexes()

    # 2. then load all CSV data
    load_menu()
    load_customers()
    load_drivers()
    load_orders()

    # 3. create or verify the SQL summary table
    init_azure_sql()

    print("[OK] All data seeded successfully.")
# ---------------------------------------------------------------------
if __name__ == "__main__":
    main()

