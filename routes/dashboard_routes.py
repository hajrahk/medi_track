"""Dashboard blueprint with live KPIs, recent transactions, and Chart.js data API."""
import shutil

from flask import Blueprint, jsonify, render_template

from config import Config
from database.connection import check_connection, fetch_one
from services.auth_service import login_required
from services.inventory_service import get_recent_transactions
from services.ocr_service import tesseract_ready
from services.report_service import get_dashboard_chart_data
from image_processing.text_extraction import resolve_tesseract_cmd

bp = Blueprint("dashboard", __name__)


def tesseract_status():
    path = resolve_tesseract_cmd()
    if path:
        return True, path
    return False, "Tesseract not found (install Tesseract OCR to enable auto-fill)"


def _get_live_stats():
    row = fetch_one(
        """
        SELECT
            (SELECT COUNT(*) FROM dbo.Medicines WHERE IsActive = 1) AS total_medicines,
            (SELECT COUNT(*) FROM dbo.Batches) AS total_batches,
            (SELECT ISNULL(SUM(AvailableQuantity), 0) FROM dbo.Inventory) AS total_stock,
            (SELECT COUNT(*) FROM dbo.vw_ExpiryAlerts WHERE ExpiryStatus = 'Expired') AS expired_batches,
            (SELECT COUNT(*) FROM dbo.vw_ExpiryAlerts WHERE ExpiryStatus IN ('Critical', 'Near Expiry')) AS near_expiry_batches,
            (SELECT COUNT(*) FROM dbo.vw_LowStockMedicines) AS low_stock_medicines
        """
    )
    return row or {}


@bp.route("/")
@login_required
def index():
    db_ok, db_msg = check_connection()
    ocr_ok, ocr_msg = tesseract_status()
    stats = _get_live_stats() if db_ok else {}
    recent_tx = get_recent_transactions(limit=8) if db_ok else []
    return render_template(
        "dashboard.html",
        db_ok=db_ok,
        db_msg=db_msg,
        ocr_ok=ocr_ok,
        ocr_msg=ocr_msg,
        stats=stats,
        recent_tx=recent_tx,
    )


@bp.route("/api/dashboard/charts")
@login_required
def chart_data():
    return jsonify(get_dashboard_chart_data())
