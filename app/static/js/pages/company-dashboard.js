import { api } from '../api.js';
import { t } from '../i18n.js';
import { h, mount, empty, toastError } from '../ui.js';
import { proposalList } from './company-proposals.js';

export async function init() {
  try {
    const d = await api('/company/dashboard');
    document.querySelectorAll('[data-stat]').forEach((el) => { el.textContent = d[el.dataset.stat] ?? 0; });
    mount('#incoming', d.recent.length ? proposalList(d.recent) : empty(t('company.no_incoming')));
    if (!d.history_count) mount('#dash-warnings', h('p', { class: 'alert' }, t('warn.no_history')));
  } catch (err) { toastError(err); }
}
