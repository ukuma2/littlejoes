# Little Joe's Hybrid Order Platform

Proof-of-concept web application for ICT320 Task 3. The system captures pizza orders in Azure Cosmos DB (Mongo API), generates kitchen/driver dockets, and rolls up daily performance metrics into Azure SQL.

## Project Structure

```
littlejoes/
  app.py                 # Flask entry point
  aggregate.py           # Mongo aggregation → Azure SQL upsert
  db.py                  # Connection helpers for Cosmos + SQL
  orders.py              # Order creation, pricing, docket persistence
  services/pdf_service.py# ReportLab PDF generation for summaries
  scripts/
    seed_data.py         # Seeds Mongo collections and SQL table
    test.py              # Smoke test for env + connectivity
  templates/             # Jinja templates for UI
  static/                # CSS and promo media
  data/                  # CSV fixtures for seeding
  sql/daily_summary.sql  # Standalone SQL DDL for summary table
  env.sample             # Environment variable template
  requirements.txt       # Python dependencies
```

## Prerequisites

- Python 3.10+
- Azure Cosmos DB (Mongo API) connection string
- Azure SQL Database (serverless/free tier)
- ReportLab dependencies (handled via `pip install -r requirements.txt`)

## Setup

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate  # or source .venv/bin/activate on macOS/Linux
   pip install -r requirements.txt
   ```
2. Copy `env.sample` to `.env` and populate with real credentials:
   ```
   MONGO_URI=...
   MONGO_DB=littlejoes
   SQL_SERVER=your-sql-server.database.windows.net
   SQL_DATABASE=LittleJoes
   SQL_UID=...
   SQL_PWD=...
   FLASK_SECRET_KEY=...
   ```
3. Run the smoke test to verify connectivity:
   ```bash
   python scripts/test.py
   ```
4. Seed the databases (customers, menu, drivers, sample orders, SQL DDL):
   ```bash
   python scripts/seed_data.py
   ```

## Running the App

```bash
flask --app app.py run  # or python app.py
```

Key routes:
- `GET /` – dashboard with stats, recent orders, promo panel, latest summary
- `GET|POST /orders/new` – order capture form with live totals
- `GET /orders/<order_id>` – order details and docket shortcuts
- `GET /orders/<order_id>/docket/<doc_type>` – printable kitchen/driver dockets
- `POST /aggregate/run` – trigger Mongo aggregation → SQL upsert
- `GET /summaries` – daily summaries list (SQL)
- `GET /api/summaries` – JSON export of summaries
- `GET /summaries.pdf` – ReportLab PDF download

## Deployment Notes

- `scripts/test.py` confirms connectivity before deployment.
- `sql/daily_summary.sql` can be executed manually in Azure SQL to create the target table.
- Keep `.env` out of source control; provide `env.sample` for markers.

## Testing

- `scripts/test.py` smoke test (imports, env vars, Cosmos ping, SQL query, PDF generation).
- Manual flow: seed → create order → inspect dockets → run aggregate → download PDF and JSON summaries (screenshots documented in assessment report).

## Acknowledgements

- Flask, PyMongo, pyodbc, ReportLab, python-dotenv.
- Data inspired by ICT320 Task 3 brief for Joe's Pizzeria.
