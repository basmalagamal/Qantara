import { api } from '../api.js';
import { t, money, num } from '../i18n.js';
import { h, mount, empty, toastError } from '../ui.js';
import { barChart } from '../charts.js';

const chartOrEmpty = (sel, rows) => {
  const el = document.querySelector(sel);
  if (!rows.length || rows.every((r) => !r.value)) return mount(el, empty(t('common.none')));
  barChart(el, rows);
};

export async function init() {
  try {
    const d = await api('/company/analytics');
    chartOrEmpty('#chart-status', Object.entries(d.submissions_by_status).map(([k, v]) => ({ label: t(`status.${k}`), value: v })));
    chartOrEmpty('#chart-rec', Object.entries(d.recommendations).map(([k, v]) => ({ label: t(`rec.${k}`), value: v })));
    chartOrEmpty('#chart-tech', Object.entries(d.history_by_technology).map(([k, v]) => ({ label: k, value: v })));
    const offers = Object.entries(d.offers);
    mount('#offer-summary',
      h('dl', { class: 'kv' }, h('dt', {}, t('company.a.received')), h('dd', {}, num(d.received)),
        h('dt', {}, t('company.a.decided')), h('dd', {}, num(d.decided)),
        h('dt', {}, t('company.history_count')), h('dd', {}, num(d.history_count))),
      offers.length ? h('ul', { class: 'req-list' }, offers.map(([c, o]) => h("li", {}, `${c}: ${num(o.count)} · ${money(o.total, c)}`))) : empty(t('company.no_offers')));
  } catch (err) { toastError(err); }
}
