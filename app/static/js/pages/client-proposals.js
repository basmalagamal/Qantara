import { api } from '../api.js';
import { t, date, money } from '../i18n.js';
import { h, mount, badge, empty, toastError } from '../ui.js';

export async function init() {
  try {
    const rows = await api('/client/submissions');
    if (!rows.length) return mount('#proposals-list', empty(t('client.no_proposals')));
    mount('#proposals-list', h('div', { class: 'table-wrap' }, h('table', {},
      h('thead', {}, h('tr', {}, ['client.project_title', 'client.company', 'client.sent_at', 'client.updated', 'client.price', ''].map((k) => h('th', {}, k ? t(k) : '')))),
      h('tbody', {}, rows.map((s) => h('tr', {},
        h('td', {}, h('a', { href: `/client/projects/${s.project_id}` }, s.project_title)),
        h('td', {}, s.company_name), h('td', {}, date(s.sent_at)), h('td', {}, date(s.updated_at)),
        h('td', { class: 'num' }, s.offer ? money(s.offer.price, s.offer.currency) : '—'),
        h('td', {}, badge(s.status))))))));
  } catch (err) { toastError(err); }
}
