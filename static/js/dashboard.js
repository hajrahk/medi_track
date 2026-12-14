// Render the 4 live Chart.js visualizations on the MediTrack Dashboard.
document.addEventListener('DOMContentLoaded', async () => {
  if (typeof Chart === 'undefined') return;
  try {
    const resp = await fetch('/api/dashboard/charts');
    if (!resp.ok) return;
    const data = await resp.json();

    const catCtx = document.getElementById('categoryChart');
    if (catCtx) {
      new Chart(catCtx, {
        type: 'bar',
        data: {
          labels: data.stock_by_category.labels,
          datasets: [{
            label: 'Available Units',
            data: data.stock_by_category.values,
            backgroundColor: '#159A91',
            borderRadius: 6,
          }],
        },
        options: { responsive: true, plugins: { legend: { display: false } } },
      });
    }

    const expCtx = document.getElementById('expiryChart');
    if (expCtx) {
      new Chart(expCtx, {
        type: 'doughnut',
        data: {
          labels: data.expiry_breakdown.labels,
          datasets: [{
            data: data.expiry_breakdown.values,
            backgroundColor: ['#dc3545', '#fd7e14', '#0dcaf0', '#198754'],
          }],
        },
        options: { responsive: true, plugins: { legend: { position: 'bottom' } } },
      });
    }

    const nearCtx = document.getElementById('nearExpiryChart');
    if (nearCtx) {
      new Chart(nearCtx, {
        type: 'bar',
        data: {
          labels: data.near_expiry_stock.labels,
          datasets: [{
            label: 'Units Expiring Soon',
            data: data.near_expiry_stock.values,
            backgroundColor: '#fd7e14',
            borderRadius: 6,
          }],
        },
        options: { indexAxis: 'y', responsive: true, plugins: { legend: { display: false } } },
      });
    }

    const txCtx = document.getElementById('monthlyTxChart');
    if (txCtx) {
      new Chart(txCtx, {
        type: 'line',
        data: {
          labels: data.monthly_transactions.labels,
          datasets: [
            { label: 'Units In', data: data.monthly_transactions.units_in, borderColor: '#159A91', tension: 0.3 },
            { label: 'Units Out', data: data.monthly_transactions.units_out, borderColor: '#173B57', tension: 0.3 },
          ],
        },
        options: { responsive: true },
      });
    }
  } catch (_) {}
});
