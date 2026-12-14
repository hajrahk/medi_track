// Live client-side quick filter on inventory table when typing in the search box.
document.addEventListener('DOMContentLoaded', () => {
  const input = document.getElementById('inventorySearch');
  const table = document.getElementById('inventoryTable');
  if (!input || !table) return;

  input.addEventListener('input', () => {
    const term = input.value.trim().toLowerCase();
    table.querySelectorAll('tbody tr').forEach(row => {
      const text = row.textContent.toLowerCase();
      row.style.display = !term || text.includes(term) ? '' : 'none';
    });
  });
});
