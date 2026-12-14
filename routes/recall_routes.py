"""Medicine recall and quarantine management routes."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from services.auth_service import login_required
from services.recall_service import (
    create_recall,
    get_selectable_batches,
    list_recalls,
    update_recall_status,
)

bp = Blueprint("recall", __name__)


@bp.route("/recalls")
@login_required
def index():
    return render_template(
        "recalls.html",
        recalls=list_recalls(),
        batches=get_selectable_batches(),
    )


@bp.route("/recalls/create", methods=["POST"])
@login_required
def create():
    title = request.form.get("recall_title", "").strip()
    desc = request.form.get("description", "").strip()
    batch_ids = request.form.getlist("batch_ids")
    try:
        create_recall(title, desc, batch_ids, session["user_id"])
        flash("Recall created and affected batch(es) quarantined from normal issuance.", "warning")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("recall.index"))


@bp.route("/recalls/<int:recall_id>/status", methods=["POST"])
@login_required
def change_status(recall_id):
    new_status = request.form.get("recall_status", "").strip()
    try:
        update_recall_status(recall_id, new_status, session["user_id"])
        flash(f"Recall status updated to {new_status}.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("recall.index"))
