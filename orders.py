"""
orders.py
---------
Order helpers for creating and retrieving orders in MongoDB.

Responsibilities:
- Build an order document from form input
- Price calculation from menu (subtotal, delivery fee)
- Driver assignment by suburb (uses drivers.csv data loaded into Mongo)
"""

from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
from uuid import uuid4
from db import mongo


def parse_items(raw: str) -> List[str]:
    """
    Parse a form string like 'P_MARG:2|P_PEP:1' into an array of tokens.
    Empty parts are removed.
    """
    tokens = [t.strip() for t in (raw or "").split("|")]
    return [t for t in tokens if t]


def find_driver_for_suburb(suburb: str) -> Dict:
    """
    Return an active driver who covers the suburb.
    Picks the first match; fine for demo/assessment.
    """
    db = mongo()
    return db.drivers.find_one({"active": True, "suburbs": suburb}) or \
           db.drivers.find_one({"active": True})


def price_from_menu(items: List[str]) -> Tuple[float, List[Dict[str, Any]]]:
    """
    Sum item prices using the menu collection and quantities.
    Items are strings like 'SKU[:qty]'.
    """
    db = mongo()
    subtotal = 0.0
    details: List[Dict[str, Any]] = []
    for token in items:
        parts = token.split(":")
        sku = parts[0].strip()
        qty = float(parts[1]) if len(parts) > 1 and parts[1] else 1.0
        menu_item = db.menu.find_one({"sku": sku})
        if not menu_item:
            continue
        unit_price = float(menu_item["price_dollars"])
        line_total = round(unit_price * qty, 2)
        subtotal += line_total
        details.append({
            "sku": sku,
            "name": menu_item.get("name", sku),
            "qty": qty,
            "unit_price": unit_price,
            "category": menu_item.get("category"),
            "line_total": line_total,
        })
    return round(subtotal, 2), details


def create_order(form, customer=None):
    """
    Create an order from form data.
    Accepts optional `customer` dict. If not provided, resolve from form['customer_id']
    or create a new customer when form provides a free-text customer_name.
    """
    # ensure we can access mongo
    db = mongo()

    cust = customer
    if not cust:
        # try resolve by selected id
        cid = (form.get("customer_id") or "").strip()
        if cid:
            cust = db.customers.find_one({"id": cid})
            if not cust:
                # compatibility: allow numeric ids stored as ints
                try:
                    cust = db.customers.find_one({"id": int(cid)})
                except ValueError:
                    cust = None

        # fallback: free-text new customer name
        if not cust:
            name = (form.get("customer_name") or "").strip()
            if name:
                generated_id = f"cus_{uuid4().hex[:6]}"
                cust = {
                    "id": generated_id,
                    "name": name,
                    "phone": (form.get("phone") or "").strip(),
                    "address": (form.get("address") or "").strip(),
                    "suburb": (form.get("suburb") or "").strip(),
                }
                db.customers.insert_one(cust)

    if not cust:
        raise ValueError("create_order: customer not found or provided")

    # Basic fields from the form
    items_tokens = parse_items(form.get("items"))
    suburb = form.get("customer_suburb") or cust.get("suburb")
    subtotal, line_items = price_from_menu(items_tokens)
    if not line_items:
        raise ValueError("No valid menu items found in the order.")

    # Flat delivery fee for demo
    delivery_fee = 3.50 if suburb else 0.0
    total = round(subtotal + delivery_fee, 2)

    # Driver selection & commission
    driver = find_driver_for_suburb(suburb)
    commission_rate = float(driver.get("commission_rate", 0.10)) if driver else 0.10

    # Build order record
    now = datetime.now(timezone.utc)
    # build a safe customer_address from available fields
    addr_parts = []
    if cust.get("street"):
        addr_parts.append(cust.get("street"))
    elif cust.get("address"):
        addr_parts.append(cust.get("address"))
    if cust.get("suburb"):
        addr_parts.append(cust.get("suburb"))
    postcode = cust.get("postcode")
    if postcode not in (None, ""):
        addr_parts.append(str(postcode))
    customer_address = ", ".join(p for p in addr_parts if p)

    # build order_doc (customer_address code already applied)
    order_doc = {
        "order_date": now.date().isoformat(),
        "created_at": now,
        "customer_id": cust.get("id"),
        "customer_name": cust.get("name", ""),
        "customer_phone": cust.get("phone", ""),
        "customer_address": customer_address,
        "customer_suburb": cust.get("suburb", ""),
        "items": items_tokens,
        "line_items": line_items,
        "subtotal_dollars": subtotal,
        "delivery_fee_dollars": delivery_fee,
        "total_dollars": total,
        "driver_id": driver["id"] if driver else "drv_unknown",
        "driver_name": driver["name"] if driver else "Unassigned",
        "commission_rate": commission_rate,
        "status": form.get("status", "PLACED"),
        "payment_method": form.get("payment_method", "card"),
    }

    # Friendly ID - prefer provided value otherwise generate a stable string id.
    provided_id = (form.get("id") or "").strip()
    if provided_id:
        order_doc["id"] = provided_id
    else:
        order_doc["id"] = f"ord_{int(now.timestamp() * 1000)}"
        # Collision extremely unlikely, but safeguard with uuid suffix
        if db.orders.find_one({"id": order_doc["id"]}):
            order_doc["id"] = f"ord_{uuid4().hex[:8]}"

    # insert the order document into Mongo and persist dockets
    inserted = db.orders.insert_one(order_doc)
    # optional: keep Mongo ObjectId on the doc
    order_doc["_id"] = inserted.inserted_id

    # now persist related docket documents which need order_doc["id"]
    persist_order_dockets(order_doc, db=db)

    return order_doc


def get_order(order_id: str) -> Dict | None:
    """Fetch one order by friendly id."""
    db = mongo()
    order = db.orders.find_one({"id": order_id})
    if not order:
        try:
            numeric_id = int(order_id)
        except (TypeError, ValueError):
            numeric_id = None
        if numeric_id is not None:
            order = db.orders.find_one({"id": numeric_id})
    if not order:
        return None
    if not order.get("line_items"):
        _, details = price_from_menu(order.get("items", []))
        order["line_items"] = details
    return order


def list_order_dockets(order_id: str) -> List[Dict[str, Any]]:
    """Return all persisted dockets for an order."""
    db = mongo()
    query = {"order_id": order_id}
    results = list(db.order_dockets.find(
        query,
        {"_id": 0}
    ).sort("doc_type", 1))
    if not results:
        try:
            numeric_id = int(order_id)
        except (TypeError, ValueError):
            numeric_id = None
        if numeric_id is not None:
            results = list(db.order_dockets.find(
                {"order_id": numeric_id},
                {"_id": 0}
            ).sort("doc_type", 1))
    return results


def get_order_docket(order_id: str, doc_type: str) -> Dict[str, Any] | None:
    """Fetch a single docket document."""
    db = mongo()
    doc = db.order_dockets.find_one(
        {"order_id": order_id, "doc_type": doc_type},
        {"_id": 0}
    )
    if doc:
        return doc
    try:
        numeric_id = int(order_id)
    except (TypeError, ValueError):
        numeric_id = None
    if numeric_id is None:
        return None
    return db.order_dockets.find_one(
        {"order_id": numeric_id, "doc_type": doc_type},
        {"_id": 0}
    )


def persist_order_dockets(order_doc: Dict[str, Any], db=None) -> None:
    """Persist driver and kitchen dockets as separate Mongo documents."""
    from copy import deepcopy

    if db is None:
        db = mongo()

    order_key = str(order_doc["id"])
    base_meta = {
        "order_id": order_key,
        "order_date": order_doc["order_date"],
        "created_at": order_doc["created_at"],
    }

    customer_payload = {
        "name": order_doc["customer_name"],
        "phone": order_doc["customer_phone"],
        "address": order_doc["customer_address"],
        "suburb": order_doc["customer_suburb"],
    }

    kitchen_payload = {
        **base_meta,
        "customer": customer_payload,
        "items": deepcopy(order_doc.get("line_items", [])),
        "notes": {
            "status": order_doc.get("status"),
            "payment_method": order_doc.get("payment_method"),
        },
    }

    driver_payload = {
        **base_meta,
        "customer": customer_payload,
        "driver": {
            "id": order_doc.get("driver_id"),
            "name": order_doc.get("driver_name"),
            "commission_rate": order_doc.get("commission_rate"),
        },
        "financials": {
            "subtotal": order_doc.get("subtotal_dollars"),
            "delivery_fee": order_doc.get("delivery_fee_dollars"),
            "total": order_doc.get("total_dollars"),
        },
        "status": order_doc.get("status"),
        "payment_method": order_doc.get("payment_method"),
    }

    for doc_type, payload in (
        ("kitchen", kitchen_payload),
        ("driver", driver_payload),
    ):
        db.order_dockets.replace_one(
            {"order_id": order_key, "doc_type": doc_type},
            {
                "order_id": order_key,
                "doc_type": doc_type,
                "created_at": order_doc["created_at"],
                "payload": payload,
            },
            upsert=True,
        )
