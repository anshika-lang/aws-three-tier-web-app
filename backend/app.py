"""Application Tier REST API (Flask + PostgreSQL on Amazon RDS)."""

import logging
import os
from datetime import datetime, timezone
from flask import Flask, jsonify, request
from db import DBConnection, dict_cursor
from metadata import get_instance_metadata

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("three_tier_api")

VALID_STATUSES = {"pending", "in_progress", "completed"}
VALID_PRIORITIES = {"low", "medium", "high"}

app = Flask(__name__)


def _serialize_item(row):
    """Convert a database row dictionary into JSON-safe types."""
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "category": row["category"],
        "status": row["status"],
        "priority": row["priority"],
        "quantity": row["quantity"],
        "createdAt": row["created_at"].isoformat() if row["created_at"] else None,
        "updatedAt": row["updated_at"].isoformat() if row["updated_at"] else None,
    }


def _validate_item_payload(payload, partial=False):
    """Validate and normalize request JSON for creating or updating an item."""
    if not isinstance(payload, dict):
        return None, "Request body must be a JSON object."

    cleaned = {}

    if "title" in payload or not partial:
        title = str(payload.get("title", "")).strip()
        if not title:
            return None, "Field 'title' is required and cannot be empty."
        if len(title) > 200:
            return None, "Field 'title' must be 200 characters or fewer."
        cleaned["title"] = title

    if "description" in payload:
        cleaned["description"] = str(payload.get("description") or "").strip()
    elif not partial:
        cleaned["description"] = ""

    if "category" in payload:
        category = str(payload.get("category") or "General").strip()
        if not category or len(category) > 80:
            return None, "Field 'category' must be 1 to 80 characters."
        cleaned["category"] = category
    elif not partial:
        cleaned["category"] = "General"

    if "status" in payload:
        status = str(payload.get("status", "")).strip()
        if status not in VALID_STATUSES:
            return None, f"Field 'status' must be one of {sorted(VALID_STATUSES)}."
        cleaned["status"] = status
    elif not partial:
        cleaned["status"] = "pending"

    if "priority" in payload:
        priority = str(payload.get("priority", "")).strip()
        if priority not in VALID_PRIORITIES:
            return None, f"Field 'priority' must be one of {sorted(VALID_PRIORITIES)}."
        cleaned["priority"] = priority
    elif not partial:
        cleaned["priority"] = "medium"

    if "quantity" in payload:
        try:
            quantity = int(payload["quantity"])
        except (TypeError, ValueError):
            return None, "Field 'quantity' must be a non-negative integer."
        if quantity < 0:
            return None, "Field 'quantity' must be 0 or greater."
        cleaned["quantity"] = quantity
    elif not partial:
        cleaned["quantity"] = 1

    if partial and not cleaned:
        return None, "Provide at least one updatable field."

    return cleaned, None


@app.after_request
def attach_instance_headers(response):
    """Expose App Tier EC2 metadata headers and prevent stale API caching."""
    meta = get_instance_metadata()
    response.headers["X-App-Instance-Id"] = meta["instanceId"]
    response.headers["X-App-Private-IP"] = meta["privateIp"]
    response.headers["X-App-AZ"] = meta["availabilityZone"]
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response


@app.get("/api/health")
def health_check():
    """Health check used by the Internal ALB and Web UI telemetry."""
    meta = get_instance_metadata()
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        with DBConnection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
        return jsonify(
            {
                "status": "healthy",
                "database": "connected",
                "timestamp": now_iso,
                "instance": meta,
            }
        ), 200
    except Exception as exc:
        logger.exception("Health check database failure: %s", exc)
        return jsonify(
            {
                "status": "unhealthy",
                "database": "disconnected",
                "error": str(exc),
                "timestamp": now_iso,
                "instance": meta,
            }
        ), 503


@app.get("/api/items")
def list_items():
    """List inventory/task items with optional status, category, and search filters."""
    status = request.args.get("status", "").strip()
    category = request.args.get("category", "").strip()
    search = request.args.get("search", "").strip()

    clauses = []
    params = []

    if status and status != "all":
        if status not in VALID_STATUSES:
            return jsonify({"error": f"Invalid status filter '{status}'."}), 400
        clauses.append("status = %s")
        params.append(status)

    if category and category != "all":
        clauses.append("category = %s")
        params.append(category)

    if search:
        clauses.append("(title ILIKE %s OR description ILIKE %s OR category ILIKE %s)")
        like_term = f"%{search}%"
        params.extend([like_term, like_term, like_term])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT id, title, description, category, status, priority, quantity, created_at, updated_at
        FROM items
        {where_sql}
        ORDER BY created_at DESC, id DESC;
    """

    with DBConnection() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

    return jsonify(
        {
            "items": [_serialize_item(row) for row in rows],
            "count": len(rows),
            "instance": get_instance_metadata(),
        }
    ), 200


@app.get("/api/items/<int:item_id>")
def get_item(item_id):
    """Fetch a single item by ID."""
    with DBConnection() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                SELECT id, title, description, category, status, priority, quantity, created_at, updated_at
                FROM items
                WHERE id = %s;
                """,
                (item_id,),
            )
            row = cur.fetchone()

    if row is None:
        return jsonify({"error": f"Item {item_id} not found."}), 404

    return jsonify({"item": _serialize_item(row), "instance": get_instance_metadata()}), 200


@app.post("/api/items")
def create_item():
    """Create a new task/inventory record in Amazon RDS."""
    payload = request.get_json(silent=True)
    cleaned, err = _validate_item_payload(payload, partial=False)
    if err:
        return jsonify({"error": err}), 400

    with DBConnection() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                """
                INSERT INTO items (title, description, category, status, priority, quantity)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, title, description, category, status, priority, quantity, created_at, updated_at;
                """,
                (
                    cleaned["title"],
                    cleaned["description"],
                    cleaned["category"],
                    cleaned["status"],
                    cleaned["priority"],
                    cleaned["quantity"],
                ),
            )
            row = cur.fetchone()

    return jsonify({"item": _serialize_item(row), "instance": get_instance_metadata()}), 201


@app.route("/api/items/<int:item_id>", methods=["PUT", "PATCH"])
def update_item(item_id):
    """Update an existing task/inventory record."""
    payload = request.get_json(silent=True)
    partial = request.method == "PATCH"
    cleaned, err = _validate_item_payload(payload, partial=partial)
    if err:
        return jsonify({"error": err}), 400

    assignments = [f"{col} = %s" for col in cleaned]
    assignments.append("updated_at = NOW()")
    params = list(cleaned.values()) + [item_id]

    with DBConnection() as conn:
        with dict_cursor(conn) as cur:
            cur.execute(
                f"""
                UPDATE items
                SET {', '.join(assignments)}
                WHERE id = %s
                RETURNING id, title, description, category, status, priority, quantity, created_at, updated_at;
                """,
                params,
            )
            row = cur.fetchone()

    if row is None:
        return jsonify({"error": f"Item {item_id} not found."}), 404

    return jsonify({"item": _serialize_item(row), "instance": get_instance_metadata()}), 200


@app.delete("/api/items/<int:item_id>")
def delete_item(item_id):
    """Delete an item by ID."""
    with DBConnection() as conn:
        with dict_cursor(conn) as cur:
            cur.execute("DELETE FROM items WHERE id = %s RETURNING id;", (item_id,))
            row = cur.fetchone()

    if row is None:
        return jsonify({"error": f"Item {item_id} not found."}), 404

    return jsonify({"deletedId": row["id"], "instance": get_instance_metadata()}), 200


@app.errorhandler(Exception)
def handle_unexpected_error(exc):
    logger.exception("Unhandled API exception: %s", exc)
    return jsonify({"error": "Internal server error."}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
