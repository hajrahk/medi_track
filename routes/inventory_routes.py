"""Inventory management routes: batch stock overview, receive, adjust, return, quarantine."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from services.auth_service import login_required
from services.inventory_service import (
    adjust_or_return_stock,
    get_batch_details,
    get_batch_transactions,
    get_recent_transactions,
    list_inventory,
    receive_stock,
)
from services.medicine_service import get_catalogue_lookups

bp = Blueprint("inventory", __name__)


@bp.route("/inventory")
@login_required
def index():
    q = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "").strip()
    expiry_filter = request.args.get("expiry", "").strip()
    items = list_inventory(search=q, status_filter=status_filter, expiry_filter=expiry_filter)
    transactions = get_recent_transactions(limit=20)
    return render_template(
        "inventory.html",
        items=items,
        transactions=transactions,
        q=q,
        status_filter=status_filter,
        expiry_filter=expiry_filter,
    )


@bp.route("/inventory/batch/<int:batch_id>")
@login_required
def batch_detail(batch_id):
    batch = get_batch_details(batch_id)
    if not batch:
        flash("Batch not found.", "danger")
        return redirect(url_for("inventory.index"))
    transactions = get_batch_transactions(batch_id)
    lookups = get_catalogue_lookups()
    return render_template(
        "batch_details.html",
        batch=batch,
        transactions=transactions,
        suppliers=lookups["suppliers"],
    )


@bp.route("/inventory/batch/<int:batch_id>/receive", methods=["POST"])
@login_required
def receive(batch_id):
    try:
        qty = int(request.form.get("quantity", "0"))
        ref = request.form.get("reference", "").strip()
        remarks = request.form.get("remarks", "").strip()
        receive_stock(batch_id, session["user_id"], qty, ref, remarks)
        flash(f"Received {qty} unit(s) into batch stock.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    except Exception as exc:
        flash(f"Failed to receive stock: {exc}", "danger")
    return redirect(url_for("inventory.batch_detail", batch_id=batch_id))


@bp.route("/inventory/batch/<int:batch_id>/adjust", methods=["POST"])
@login_required
def adjust(batch_id):
    try:
        tx_type = request.form.get("transaction_type", "Stock Adjustment")
        qty = int(request.form.get("quantity", "0"))
        direction = request.form.get("direction", "subtract")
        if tx_type == "Stock Returned":
            delta = abs(qty)
        elif tx_type == "Stock Quarantined":
            delta = -abs(qty)
        else:
            delta = abs(qty) if direction == "add" else -abs(qty)

        ref = request.form.get("reference", "").strip()
        remarks = request.form.get("remarks", "").strip()
        adjust_or_return_stock(batch_id, session["user_id"], tx_type, delta, ref, remarks)
        flash(f"{tx_type} recorded ({delta:+d} units).", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    except Exception as exc:
        flash(f"Stock update failed: {exc}", "danger")
    return redirect(url_for("inventory.batch_detail", batch_id=batch_id))
