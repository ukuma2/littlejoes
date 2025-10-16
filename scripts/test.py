# smoke_test.py
import os, sys
from io import BytesIO

# 0) get package versions safely
try:
    from importlib.metadata import version
    v_flask     = version("flask")
    v_pymongo   = version("pymongo")
    v_pyodbc    = version("pyodbc")
    v_reportlab = version("reportlab")
    v_dotenv    = version("python-dotenv")
except Exception as e:
    print("[FAIL] Could not read package versions:", e)
    sys.exit(1)

# 1) imports (fail fast if any missing)
try:
    from dotenv import load_dotenv
    from pymongo import MongoClient
    import pyodbc
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
except Exception as e:
    print("[FAIL] Import error:", e)
    sys.exit(1)

print("[OK] Imports:",
      f"Flask {v_flask},",
      f"PyMongo {v_pymongo},",
      f"pyodbc {v_pyodbc},",
      f"ReportLab {v_reportlab},",
      f"python-dotenv {v_dotenv}")

# 2) load .env and check required vars
load_dotenv()
required = ["MONGO_URI", "MONGO_DB", "SQL_SERVER", "SQL_DATABASE", "SQL_UID", "SQL_PWD"]
missing = [k for k in required if not os.getenv(k)]
if missing:
    print("[FAIL] Missing env vars:", ", ".join(missing))
    sys.exit(1)
print("[OK] .env loaded and required keys present")

# 3) Mongo (Cosmos Mongo API) ping
try:
    client = MongoClient(os.getenv("MONGO_URI"), serverSelectionTimeoutMS=6000)
    client.admin.command("ping")
    db = client[os.getenv("MONGO_DB")]
    print("[OK] Mongo ping. Collections:", db.list_collection_names())
except Exception as e:
    print("[FAIL] Mongo connection:", e)
    sys.exit(1)

# 4) Azure SQL connect + trivial query
try:
    conn = pyodbc.connect(
        "Driver={ODBC Driver 18 for SQL Server};"
        f"Server={os.getenv('SQL_SERVER')};"
        f"Database={os.getenv('SQL_DATABASE')};"
        f"UID={os.getenv('SQL_UID')};PWD={os.getenv('SQL_PWD')};"
        "Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"
    )
    with conn:
        cur = conn.cursor()
        cur.execute("SELECT CAST(1 AS int) AS one;")
        print("[OK] SQL connect. Test result:", cur.fetchone())
except Exception as e:
    print("[FAIL] SQL connection:", e)
    sys.exit(1)

# 5) ReportLab quick check (generate 1-page PDF in memory)
try:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 800, "Little Joe's - PDF smoke test")
    c.showPage(); c.save()
    assert buf.getbuffer().nbytes > 0
    print("[OK] ReportLab generated PDF bytes:", buf.getbuffer().nbytes)
except Exception as e:
    print("[FAIL] ReportLab:", e)
    sys.exit(1)

print("\nAll good [OK]  (libs import, env, Mongo ping, SQL connect, PDF gen)")
