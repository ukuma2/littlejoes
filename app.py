"""
app.py
------
Flask web application for Little Joe's.

Features:
- New order form
- Order detail page
- Daily summaries list (from Azure SQL)
- Manual trigger to run Mongo aggregation -> SQL

This app reads configuration from .env via db.py helpers.
"""

from __future__ import annotations
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_file
from db import mongo, sql_conn
from orders import create_order, get_order, list_order_dockets, get_order_docket
from aggregate import generate_daily_summary
from io import BytesIO
from services.pdf_service import render_summary_pdf
from bson import ObjectId

app = Flask(__name__)
app.secret_key = (  # safe for demo only; use .env in production
    __import__("os").getenv("FLASK_SECRET_KEY", "dev-secret")
)


@app.route("/")
def home():
    db = mongo()
    stats = {
        "orders": db.orders.count_documents({}),
        "customers": db.customers.count_documents({}),
        "active_menu": db.menu.count_documents({"is_active": True}),
    }
    recent_orders = list(db.orders.find(
        {},
        {"_id": 0, "id": 1, "order_date": 1, "customer_name": 1, "total_dollars": 1}
    ).sort("created_at", -1).limit(5))

    latest_summary = None
    conn = None
    try:
        conn = sql_conn(with_retry=False)
        cur = conn.cursor()
        cur.execute("""
            SELECT TOP 1 date, total_orders, total_revenue, most_popular_pizza, total_driver_commission
            FROM daily_summary
            ORDER BY date DESC
        """)
        row = cur.fetchone()
        if row:
            latest_summary = {
                "date": row[0],
                "total_orders": int(row[1]),
                "total_revenue": float(row[2]),
                "most_popular_pizza": row[3],
                "total_driver_commission": float(row[4]),
            }
    except Exception:
        app.logger.info("Latest summary not available yet", exc_info=True)
    finally:
        if conn:
            conn.close()

    return render_template(
        "home.html",
        stats=stats,
        recent_orders=recent_orders,
        latest_summary=latest_summary,
    )


@app.route("/orders/new", methods=["GET", "POST"])
def order_new():
    db = mongo()
    if request.method == "POST":
        form = request.form
        customer_id = form.get("customer_id", "").strip()  # may be "" when placeholder selected
        customer_name = form.get("customer_name", "").strip()  # free-text fallback

        cust = None
        if customer_id:
            # customer_id stored as int in DB; try convert, fall back to string
            try:
                cid = int(customer_id)
            except Exception:
                cid = customer_id
            cust = db.customers.find_one({"id": cid})

        # If no customer selected but user provided a name, create a new customer
        if not cust and customer_name:
            last = db.customers.find_one(sort=[("id", -1)])
            next_id = (last.get("id") if last and isinstance(last.get("id"), int) else 0) + 1
            cust = {
                "id": next_id,
                "name": customer_name,
                "phone": form.get("phone", "").strip(),
                "address": form.get("address", "").strip(),
                "suburb": form.get("suburb", "").strip(),
            }
            db.customers.insert_one(cust)

        if not cust:
            flash("Please select an existing customer or enter a new customer name.", "danger")
            return redirect(url_for("order_new"))

        # Delegate to existing create_order helper - ensure it accepts form and cust
        try:
            order = create_order(form, cust)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("order_new"))
        except Exception as exc:
            app.logger.exception("Failed to create order")
            flash(f"Could not create order: {exc}", "danger")
            return redirect(url_for("order_new"))

        flash("Order created", "success")
        return redirect(url_for("order_show", order_id=order["id"]))

    customers = list(db.customers.find({}, {"_id": 0}).sort("name", 1))
    menu = list(db.menu.find({"is_active": True}, {"_id": 0}).sort("name", 1))
    return render_template("order_new.html", customers=customers, menu=menu)


@app.route("/orders/<order_id>")
def order_show(order_id: str):
    order = get_order(order_id)
    if not order:
        flash("Order not found.", "error")
        return redirect(url_for("order_new"))
    dockets = list_order_dockets(order_id)
    return render_template("order_show.html", order=order, dockets=dockets)


@app.route("/summaries")
def summary_list():
    rows = []
    conn = None
    try:
        conn = sql_conn()
        cur = conn.cursor()
        cur.execute("""
            SELECT date, total_orders, total_revenue, most_popular_pizza, total_driver_commission
            FROM daily_summary
            ORDER BY date DESC
        """)
        rows = cur.fetchall()
    except Exception as e:
        # If SQL is paused or unreachable, show a friendly message
        flash(f"Azure SQL not reachable yet: {e}", "warn")
    finally:
        if conn:
            conn.close()
    return render_template("summary_list.html", rows=rows)


@app.route("/aggregate/run")
def run_aggregate():
    try:
        n = generate_daily_summary()
        flash(f"Aggregation complete: {n} daily rows upserted.", "success")
    except Exception as e:
        app.logger.exception("Manual aggregation failed")
        flash(f"Aggregation failed: {e}", "error")
    return redirect(url_for("summary_list"))
@app.route("/api/summaries")
def api_summaries():
    """
    JSON API: returns all rows from Azure SQL daily_summary.
    """
    rows = []
    conn = None
    try:
        conn = sql_conn()
        cur = conn.cursor()
        cur.execute("""
            SELECT date, total_orders, total_revenue, most_popular_pizza, total_driver_commission
            FROM daily_summary
            ORDER BY date DESC
        """)
        for d, o, r, p, c in cur.fetchall():
            rows.append({
                "date": d, "total_orders": int(o),
                "total_revenue": float(r),
                "most_popular_pizza": p,
                "total_driver_commission": float(c)
            })
    finally:
        if conn: conn.close()
    return jsonify(rows)


@app.route("/orders/<order_id>/docket/<doc_type>")
def order_docket(order_id: str, doc_type: str):
    doc_type = doc_type.lower()
    if doc_type not in {"kitchen", "driver"}:
        flash("Unsupported docket type.", "error")
        return redirect(url_for("order_show", order_id=order_id))
    record = get_order_docket(order_id, doc_type)
    if not record:
        flash("Docket not found.", "error")
        return redirect(url_for("order_show", order_id=order_id))
    return render_template(
        "order_docket.html",
        docket=record,
        doc_type=doc_type,
    )

@app.route("/summaries.pdf")
def summaries_pdf():
    """
    Generates a PDF of the current daily summaries and returns it as a download.
    """
    conn = None
    try:
        conn = sql_conn()
        cur = conn.cursor()
        cur.execute("""
            SELECT date, total_orders, total_revenue, most_popular_pizza, total_driver_commission
            FROM daily_summary
            ORDER BY date DESC
        """)
        data = cur.fetchall()
    finally:
        if conn:
            conn.close()

    pdf_bytes = render_summary_pdf(data)
    return send_file(
        BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name="littlejoes_daily_summaries.pdf"
    )


@app.route("/customers/new", methods=["GET", "POST"])
def customer_new_page():
    db = mongo()
    if request.method == "POST":
        form = request.form
        # generate numeric id (fallback to timestamp)
        last = db.customers.find_one(sort=[("id", -1)])
        next_id = (last.get("id") if last and isinstance(last.get("id"), int) else 0) + 1
        cust = {
            "id": next_id,
            "name": form.get("name").strip(),
            "phone": form.get("phone", "").strip(),
            "address": form.get("address", "").strip(),
            "suburb": form.get("suburb", "").strip(),
        }
        db.customers.insert_one(cust)
        flash("Customer created", "success")
        return redirect(url_for("order_new"))
    return render_template("customers_new.html")


@app.route("/api/customers", methods=["POST"])
def api_customers_create():
    """
    Accepts JSON or form POST. Returns created customer JSON for inline-add.
    """
    db = mongo()
    payload = request.get_json() or request.form
    name = (payload.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name required"}), 400
    last = db.customers.find_one(sort=[("id", -1)])
    next_id = (last.get("id") if last and isinstance(last.get("id"), int) else 0) + 1
    cust = {
        "id": next_id,
        "name": name,
        "phone": (payload.get("phone") or "").strip(),
        "address": (payload.get("address") or "").strip(),
        "suburb": (payload.get("suburb") or "").strip(),
    }
    db.customers.insert_one(cust)
    # return minimal customer object (no mongo _id)
    return jsonify({
        "id": cust["id"],
        "name": cust["name"],
        "phone": cust["phone"],
        "address": cust["address"],
        "suburb": cust["suburb"],
    }), 201

if __name__ == "__main__":
    app.run(debug=True)
