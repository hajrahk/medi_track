"""Medicine catalogue and batch management routes."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from services.auth_service import login_required, role_required
from services.medicine_service import (
    create_batch,
    create_medicine,
    get_batches_for_medicine,
    get_catalogue_lookups,
    get_medicine_by_id,
    list_medicines,
    toggle_medicine_active,
    update_batch,
    update_medicine,
)

bp = Blueprint("medicine", __name__)


@bp.route("/medicines")
@login_required
def list_page():
    q = request.args.get("q", "").strip()
    category_id = request.args.get("category_id", type=int)
    show_inactive = request.args.get("inactive") == "1"
    medicines = list_medicines(search=q, category_id=category_id, include_inactive=show_inactive)
    lookups = get_catalogue_lookups()
    return render_template(
        "medicines.html",
        medicines=medicines,
        categories=lookups["categories"],
        q=q,
        selected_category=category_id,
        show_inactive=show_inactive,
    )


@bp.route("/medicines/add", methods=["GET", "POST"])
@login_required
def add_medicine():
    lookups = get_catalogue_lookups()
    if request.method == "POST":
        try:
            med_id = create_medicine(request.form, session["user_id"])
            flash("Medicine added to catalogue.", "success")
            return redirect(url_for("medicine.detail_page", medicine_id=med_id))
        except ValueError as exc:
            flash(str(exc), "danger")
            return render_template("add_medicine.html", lookups=lookups, form_values=request.form), 400
    return render_template("add_medicine.html", lookups=lookups, form_values={})


@bp.route("/medicines/<int:medicine_id>")
@login_required
def detail_page(medicine_id):
    med = get_medicine_by_id(medicine_id)
    if not med:
        flash("Medicine not found.", "danger")
        return redirect(url_for("medicine.list_page"))
    batches = get_batches_for_medicine(medicine_id)
    lookups = get_catalogue_lookups()
    return render_template("medicine_details.html", medicine=med, batches=batches, lookups=lookups)


@bp.route("/medicines/<int:medicine_id>/edit", methods=["POST"])
@login_required
def edit_medicine(medicine_id):
    try:
        update_medicine(medicine_id, request.form, session["user_id"])
        flash("Medicine details updated.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("medicine.detail_page", medicine_id=medicine_id))


@bp.route("/medicines/<int:medicine_id>/toggle-active", methods=["POST"])
@role_required("Admin")
def toggle_active(medicine_id):
    try:
        is_active = toggle_medicine_active(medicine_id, session["user_id"])
        flash("Medicine reactivated." if is_active else "Medicine deactivated safely.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("medicine.detail_page", medicine_id=medicine_id))


@bp.route("/medicines/<int:medicine_id>/batches/add", methods=["POST"])
@login_required
def add_batch(medicine_id):
    try:
        batch_id = create_batch(medicine_id, request.form, session["user_id"])
        flash("New batch added and inventory updated.", "success")
        return redirect(url_for("inventory.batch_detail", batch_id=batch_id))
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("medicine.detail_page", medicine_id=medicine_id))


@bp.route("/batches/<int:batch_id>/edit", methods=["POST"])
@login_required
def edit_batch(batch_id):
    try:
        update_batch(batch_id, request.form, session["user_id"])
        flash("Batch details updated.", "success")
    except ValueError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("inventory.batch_detail", batch_id=batch_id))
