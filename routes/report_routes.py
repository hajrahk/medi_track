"""Reports and CSV / Excel export routes."""
from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

from database.connection import fetch_all
from services.auth_service import login_required
from services.report_service import (
    REPORT_DEFINITIONS,
    export_csv_bytes,
    export_excel_bytes,
    get_report_data,
)

bp = Blueprint("report", __name__)


@bp.route("/reports")
@login_required
def index():
    report_key = request.args.get("type", "complete_inventory")
    if report_key not in REPORT_DEFINITIONS:
        report_key = "complete_inventory"
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()
    category_id = request.args.get("category_id", type=int)

    columns, rows = get_report_data(report_key, date_from=date_from, date_to=date_to, category_id=category_id)
    categories = fetch_all("SELECT CategoryID, CategoryName FROM dbo.Categories ORDER BY CategoryName")

    return render_template(
        "reports.html",
        reports=REPORT_DEFINITIONS,
        report_key=report_key,
        report_title=REPORT_DEFINITIONS[report_key],
        columns=columns,
        rows=rows,
        categories=categories,
        date_from=date_from,
        date_to=date_to,
        selected_category=category_id,
    )


@bp.route("/reports/export/<fmt>")
@login_required
def export_report(fmt):
    report_key = request.args.get("type", "complete_inventory")
    if report_key not in REPORT_DEFINITIONS:
        flash("Invalid report type.", "danger")
        return redirect(url_for("report.index"))

    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()
    category_id = request.args.get("category_id", type=int)

    columns, rows = get_report_data(report_key, date_from=date_from, date_to=date_to, category_id=category_id)
    title = REPORT_DEFINITIONS[report_key]

    if fmt == "csv":
        data = export_csv_bytes(columns, rows)
        return Response(
            data,
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename=meditrack_{report_key}.csv"},
        )
    if fmt == "xlsx":
        data = export_excel_bytes(title, columns, rows)
        return Response(
            data,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=meditrack_{report_key}.xlsx"},
        )

    flash("Unsupported export format.", "danger")
    return redirect(url_for("report.index", type=report_key))
