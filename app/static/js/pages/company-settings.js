import { api } from '../api.js';
import { t, num } from '../i18n.js';
import { readForm, fillForm, showFormError, toast, toastError } from '../ui.js';

export async function init() {
  const form = document.getElementById('costs-form');
  try {
    const d = await api('/company/cost-assumptions');
    fillForm(form, d.values);
    form.querySelectorAll('[data-default]').forEach((el) => {
      const v = d.defaults[el.dataset.default];
      if (v !== undefined) el.textContent = t('company.placeholder', { v: num(v, 4) });
    });
  } catch (err) { toastError(err); }
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(Object.entries(readForm(form)).filter(([, v]) => v !== null && v !== ''));
    showFormError(form, null);
    try { await api('/company/cost-assumptions', { method: 'PUT', body }); toast(t('common.saved'), 'success'); }
    catch (err) { showFormError(form, err); }
  });
}
