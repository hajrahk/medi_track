# MediTrack — User Manual

## 1. Signing In & Roles
Open `http://127.0.0.1:5000/login` and sign in with your assigned credentials.
- **Admin**: Full access to Dashboard, Medicines, Scan Medicine, Inventory, Expiry Alerts, Stock Issuance, Recalls, Reports, **User Management**, and **Settings & Audit Logs**.
- **Pharmacist / Staff**: Access to Dashboard, Medicines, Scan Medicine, OCR Verification, Inventory, Expiry Alerts, FEFO Stock Issuance, Recalls, and Reports.

---

## 2. Scanning & Verifying Medicine Packaging (End-to-End Workflow)
1. Click **Scan Medicine** in the sidebar.
2. Upload a packaging image (`JPG`, `JPEG`, or `PNG`) or click **Use Browser Camera** to capture a photo.
3. Choose an OpenCV preprocessing profile:
   - **Balanced (Recommended)**: Resize -> Grayscale -> Gaussian Blur -> CLAHE -> Otsu Thresholding.
   - **Low Light / Shadows**: Uses Median Blur + CLAHE + Adaptive Gaussian Thresholding + Opening.
   - **Clean / High-Res Label**: Gentle CLAHE without aggressive binarization.
   - **Custom**: Tune Denoise, Contrast, Thresholding, and Morphology individually.
4. Click **Upload, Preprocess & Extract Text**.
5. Review the 4 visual stages (**Original**, **Grayscale & Contrast Enhanced**, **Final Processed**, **Text Region Segmentation**) and the parsed OCR fields.
6. Click **Verify & Save**:
   - Compare the extracted fields side-by-side against the original photo.
   - Reuse an existing medicine (auto-matched when available) or enter new medicine details.
   - Confirm/correct Batch Number, Manufacturing Date, Expiry Date, Supplier, Quantity, and Prices.
   - Click **Approve & Save to Inventory** (or **Reject & Rescan** if the photo is unreadable).

---

## 3. Managing Medicines, Batches & Inventory
- **Medicines**: Search/filter catalogue, add new medicines, edit metadata, or view/add batches per medicine.
- **Inventory**: Filter all batches by medicine/batch name, batch status, or expiry status. Click **Manage** on any batch to **Receive Stock**, **Adjust / Return / Quarantine Stock**, edit batch metadata, or review its transaction ledger. Negative inventory is strictly prevented.

---

## 4. Expiry Monitoring & FEFO Stock Issuance
- **Expiry Alerts**: View dynamic **Expired**, **Critical** (≤ 30 days by default), and **Near Expiry** (≤ 90 days by default) batches with exact days remaining or days past expiry.
- **Stock Issuance (FEFO)**:
  1. Select a medicine.
  2. Review the eligible batches ordered by earliest expiry date (with blocked expired/recalled batches shown separately).
  3. Enter the quantity to issue — a live **FEFO Allocation Plan** previews single- or multi-batch splits.
  4. Click **Issue Stock (FEFO)** to deduct stock and record transactions atomically.

---

## 5. Recalls, Reports & Admin Controls
- **Recalls**: Create a recall notice and select affected batches to quarantine them immediately from FEFO issuance. Update status to `Resolved` or `Cancelled` as needed.
- **Reports**: Generate any of the 8 built-in reports (with date/category filters) and click **Export CSV** or **Export Excel**.
- **User Management & Settings (Admin only)**: Create/activate/deactivate staff accounts, customize Critical & Near-Expiry day thresholds, and audit system activity.
