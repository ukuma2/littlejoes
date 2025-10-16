"""
db.py
-----
Database helpers for the Little Joe’s hybrid stack.

• MongoDB (Cosmos API) for operational data
• Azure SQL Database for daily summaries

All connection settings come from .env.
"""

from __future__ import annotations
import os
import time
import pyodbc
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

# Mongo (Cosmos)
MONGO_URI = os.getenv("MONGO_URI")
MONGO_DB  = os.getenv("MONGO_DB", "littlejoes")

# Azure SQL
SQL_SERVER   = os.getenv("SQL_SERVER")
SQL_DATABASE = os.getenv("SQL_DATABASE")
SQL_UID      = os.getenv("SQL_UID")
SQL_PWD      = os.getenv("SQL_PWD")

AZURE_SQL_CONN = (
    "Driver={ODBC Driver 18 for SQL Server};"
    f"Server={SQL_SERVER};"
    f"Database={SQL_DATABASE};"
    f"Uid={SQL_UID};"
    f"Pwd={SQL_PWD};"
    "Encrypt=yes;"
    "TrustServerCertificate=no;"
)
_mongo_client = None


def mongo():
    """Return a cached MongoDB database handle."""
    global _mongo_client
    if _mongo_client is None:
        _mongo_client = MongoClient(MONGO_URI)
    return _mongo_client[MONGO_DB]


def sql_conn(with_retry: bool = True, attempts: int = 5, wait_seconds: int = 20):
    """
    Open a pyodbc connection to Azure SQL.
    Retries are helpful when the Serverless DB is resuming.
    """
    last_err = None
    for i in range(attempts if with_retry else 1):
        try:
            return pyodbc.connect(AZURE_SQL_CONN, timeout=20)
        except pyodbc.OperationalError as e:
            last_err = e
            time.sleep(wait_seconds)
    raise last_err
