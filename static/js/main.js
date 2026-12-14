// Global behaviour: toast notifications, sidebar toggle, Bootstrap form validation.
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.toast[data-autoshow]').forEach(el => new bootstrap.Toast(el, { delay: 5000 }).show());

  const toggle = document.getElementById('sidebarToggle');
  if (toggle) toggle.addEventListener('click', () => document.getElementById('sidebar').classList.toggle('open'));

  document.querySelectorAll('form.needs-validation').forEach(form => {
    form.addEventListener('submit', e => {
      if (!form.checkValidity()) { e.preventDefault(); e.stopPropagation(); }
      form.classList.add('was-validated');
    });
  });
});
