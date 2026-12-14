"""Expiry monitoring and FEFO stock issuance routes."""
from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from database.connection import fetch_all
from services.auth_service import login_required
from services.expiry_service import (
    get_expiry_alerts,
    get_expiry_summary,
    get_expiry_thresholds,
    sync_expired_batch_statuses,
)
from services.fefo_service import (
    get_eligible_batches,
    get_ineligible_batches,
    issue_stock_fefo,
    preview_fefo_allocation,
)

bp = Blueprint("expiry", __name__)


@bp.route("/expiry-alerts")
@login_required
def alerts_page():
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()
    sort_by = request.args.get("sort", "expiry_asc").strip()

    summary = get_expiry_summary()
    thresholds = get_expiry_thresholds()
    alerts = get_expiry_alerts(status_filter=status, search=q, sort_by=sort_by)

    return render_template(
        "expiry_alerts.html",
        summary=summary,
        thresholds=thresholds,
        alerts=alerts,
        status_filter=status,
        q=q,
        sort_by=sort_by,
    )


@bp.route("/expiry-alerts/sync", methods=["POST"])
@login_required
def sync_expired():
    updated = sync_expired_batch_statuses(session["user_id"])
    flash(f"Expiry status sync complete ({updated} batch(es) updated to Expired).", "info")
    return redirect(url_for("expiry.alerts_page"))


@bp.route("/stock-issuance")
@login_required
def issuance_page():
    medicines = fetch_all(
        """
        SELECT MedicineID, MedicineName, Strength, DosageForm, EligibleStock
        FROM dbo.vw_MedicineStockSummary
        WHERE IsActive = 1
        ORDER BY MedicineName ASC
        """
    )
    selected_med_id = request.args.get("medicine_id", type=int)
    if not selected_med_id and medicines:
        selected_med_id = medicines[0]["MedicineID"]

    eligible = get_eligible_batches(selected_med_id) if selected_med_id else []
    ineligible = get_ineligible_batches(selected_med_id) if selected_med_id else []
    total_eligible = sum(b["AvailableQuantity"] for b in eligible)

    return render_template(
        "stock_issuance.html",
        medicines=medicines,
        selected_med_id=selected_med_id,
        eligible=eligible,
        ineligible=ineligible,
        total_eligible=total_eligible,
    )


@bp.route("/api/fefo/preview/<int:medicine_id>")
@login_required
def api_fefo_preview(medicine_id):
    qty = request.args.get("qty", default=1, type=int)
    preview = preview_fefo_allocation(medicine_id, max(1, qty))
    # Serialize date objects cleanly
    for b in preview["eligible_batches"]:
        b["ExpiryDate"] = str(b["ExpiryDate"])
    return jsonify(preview)


@bp.route("/stock-issuance/issue", methods=["POST"])
@login_required
def issue_stock():
    med_id = request.form.get("medicine_id", type=int)
    qty = request.form.get("quantity", type=int)
    reference = request.form.get("reference", "").strip()
    remarks = request.form.get("remarks", "").strip()

    if not med_id or not qty or qty <= 0:
        flash("Please select a medicine and enter a positive quantity to issue.", "danger")
        return redirect(url_for("expiry.issuance_page", medicine_id=med_id or ""))

    try:
        allocations = issue_stock_fefo(med_id, session["user_id"], qty, reference, remarks)
        parts = ", ".join(f"{a['BatchNumber']} ({a['IssuedQty']}u, EXP {a['ExpiryDate']})" for a in allocations)
        flash(f"Issued {qty} unit(s) via FEFO: {parts}.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    except Exception as exc:
        flash(f"FEFO issuance failed: {exc}", "danger")

    return redirect(url_for("expiry.issuance_page", medicine_id=med_id))
