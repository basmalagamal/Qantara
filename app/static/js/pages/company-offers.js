import { api } from '../api.js';
import { t, date, money, num } from '../i18n.js';
import { h, mount, empty, toastError } from '../ui.js';

export async function init() {
  try {
    const rows = await api('/company/offers');
    if (!rows.length) return mount('#offers', empty(t('company.no_offers')));
    mount('#offers', h('div', { class: 'table-wrap' }, h('table', {},
      h('thead', {}, h('tr', {}, ['client.project_title', 'client.company', 'client.price', 'client.duration', 'client.submitted', 'company.recommendation'].map((k) => h('th', {}, t(k))))),
      h('tbody', {}, rows.map((s) => h('tr', {},
        h('td', {}, h('a', { href: `/company/proposals/${s.id}` }, s.title)), h('td', {}, s.from),
        h('td', { class: 'num' }, money(s.offer.price, s.offer.currency)),
        h('td', { class: 'num' }, `${num(s.offer.duration_weeks)} ${t('common.weeks')}`),
        h('td', {}, date(s.offer.submitted_at)), h('td', {}, s.recommendation ? t(`rec.${s.recommendation}`) : '—')))))));
  } catch (err) { toastError(err); }
}
