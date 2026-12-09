import { api } from '../api.js';
import { t, date, money, num } from '../i18n.js';
import { h, mount, badge, empty, toastError } from '../ui.js';

export async function init() {
  const id = document.body.dataset.id;
  try {
    const d = await api(`/client/projects/${id}/offers`);
    document.getElementById('compare-title').textContent = d.title;
    if (!d.offers.length) return mount('#compare', empty(t('client.no_offers')));
    const minPrice = {}; let minWeeks = Infinity;
    d.offers.forEach((s) => {
      const c = s.offer.currency;
      minPrice[c] = Math.min(minPrice[c] ?? Infinity, s.offer.price);
      minWeeks = Math.min(minWeeks, s.offer.duration_weeks);
    });
    const cols = ['client.company', 'client.match', 'client.price', 'client.duration', 'client.team', 'client.valid_until', 'client.submitted', 'client.message'];
    mount('#compare',
      h('div', { class: 'table-wrap' }, h('table', {},
        h('thead', {}, h('tr', {}, cols.map((k) => h('th', {}, t(k))))),
        h('tbody', {}, d.offers.map((s) => {
          const o = s.offer;
          const tags = [];
          if (o.price === minPrice[o.currency]) tags.push(h('span', { class: 'badge s-offer_submitted' }, t('client.lowest')));
          if (o.duration_weeks === minWeeks) tags.push(h('span', { class: 'badge s-sent' }, t('client.shortest')));
          return h('tr', {},
            h('td', {}, h('strong', {}, s.company_name), h('div', {}, tags)),
            h('td', { class: 'num' }, `${num(s.match_score, 1)}%`),
            h('td', { class: 'num' }, money(o.price, o.currency)),
            h('td', { class: 'num' }, `${num(o.duration_weeks)} ${t('common.weeks')}`),
            h('td', { class: 'num' }, o.team_size ? num(o.team_size) : '—'),
            h('td', {}, o.valid_until ? date(o.valid_until) : '—'),
            h('td', {}, date(o.submitted_at)),
            h('td', {}, o.message || '—'));
        })))),
      h('h3', {}, t('client.step3_title')),
      h('ul', { class: 'list' }, d.submissions.filter((s) => !s.offer).map((s) => h('li', { class: 'list-item' }, h('span', { class: 'grow' }, s.company_name), badge(s.status)))));
  } catch (err) { toastError(err); }
}
