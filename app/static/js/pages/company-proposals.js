import { api } from '../api.js';
import { t, date } from '../i18n.js';
import { h, mount, badge, recBadge, empty, toastError, loading } from '../ui.js';

export function proposalList(rows) {
  return h('ul', { class: 'list' }, rows.map((s) => h('li', { class: 'list-item' },
    h('span', { class: 'letter', 'aria-hidden': 'true' }, (s.from || '?').slice(0, 1).toUpperCase()),
    h('div', { class: 'grow' }, h('div', { class: 'title' }, s.title), h('div', { class: 'muted' }, t('company.from', { name: s.from }))),
    h('span', { class: 'muted' }, date(s.received_at)),
    recBadge(s.recommendation), badge(s.status, 'company'),
    h('a', { class: 'btn btn-primary btn-sm', href: `/company/proposals/${s.id}` }, t('company.review')))));
}

async function load(status) {
  mount('#proposals', loading());
  try {
    const rows = await api(`/company/submissions${status ? `?status=${encodeURIComponent(status)}` : ''}`);
    mount('#proposals', rows.length ? proposalList(rows) : empty(t('company.no_incoming')));
  } catch (err) { toastError(err); }
}

export function init() {
  const filter = document.getElementById('status-filter');
  filter.addEventListener('change', () => load(filter.value));
  load('');
}
