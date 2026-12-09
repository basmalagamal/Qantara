import { api } from '../api.js';
import { t } from '../i18n.js';
import { readForm, fillForm, showFormError, toast, toastError } from '../ui.js';

export async function init() {
  const form = document.getElementById('profile-form');
  try { fillForm(form, await api('/company/profile')); } catch (err) { toastError(err); }
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    showFormError(form, null);
    try { fillForm(form, await api('/company/profile', { method: 'PUT', body: readForm(form) })); toast(t('common.saved'), 'success'); }
    catch (err) { showFormError(form, err); }
  });
}
