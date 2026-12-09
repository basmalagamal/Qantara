import { api } from '../api.js';
import { t, num, money } from '../i18n.js';
import { h, mount, empty, chips, kindBadge, readForm, fillForm, showFormError, confirmAction, toast, toastError } from '../ui.js';

const form = () => document.getElementById('history-form');
const card = () => document.getElementById('history-form-card');

function open(row) {
  const f = form();
  f.reset();
  fillForm(f, row || { use_for_matching: true, public_reference: false, id: '' });
  showFormError(f, null);
  card().hidden = false;
  f.elements.namedItem('name').focus();
}

async function load() {
  try {
    const rows = await api('/company/history');
    if (!rows.length) return mount('#history-list', empty(t('company.no_history')));
    mount('#history-list', h('div', { class: 'table-wrap' }, h('table', {},
      h('thead', {}, h('tr', {}, ['company.h.name', 'company.h.technologies', 'company.h.industry', 'company.h.complexity', 'company.h.actual_hours', 'company.h.duration_weeks', 'company.h.team_size', 'company.h.historical_cost', ''].map((k) => h('th', {}, k ? t(k) : '')))),
      h('tbody', {}, rows.map((r) => {
        const edit = h('button', { class: 'btn btn-ghost btn-sm', type: 'button', onclick: () => open(r) }, t('common.edit'));
        const del = h('button', { class: 'btn btn-ghost btn-sm', type: 'button', onclick: async () => {
          if (!(await confirmAction(t('company.confirm_delete')))) return;
          try { await api(`/company/history/${r.id}`, { method: 'DELETE' }); load(); } catch (err) { toastError(err); }
        } }, t('common.delete'));
        return h('tr', {},
          h('td', {}, h('strong', {}, r.name), h('div', {}, kindBadge(r.data_kind))),
          h('td', {}, chips(r.technologies)), h('td', {}, r.industry || '—'),
          h('td', {}, r.complexity ? t(`complexity.${r.complexity}`) : '—'),
          h('td', { class: 'num' }, num(r.actual_hours)), h('td', { class: 'num' }, num(r.duration_weeks)),
          h('td', { class: 'num' }, num(r.team_size)), h('td', { class: 'num' }, r.historical_cost === null ? '—' : money(r.historical_cost, 'EGP')),
          h('td', {}, edit, ' ', del));
      })))));
  } catch (err) { toastError(err); }
}

export function init() {
  document.getElementById('add-history').addEventListener('click', () => open(null));
  document.getElementById('cancel-history').addEventListener('click', () => { card().hidden = true; });
  form().addEventListener('submit', async (e) => {
    e.preventDefault();
    const body = readForm(form());
    const id = body.id; delete body.id;
    for (const k of ['complexity', 'outcome']) if (!body[k]) body[k] = null;
    try {
      await api(id ? `/company/history/${id}` : '/company/history', { method: id ? 'PUT' : 'POST', body });
      card().hidden = true; toast(t('common.saved'), 'success'); load();
    } catch (err) { showFormError(form(), err); }
  });
  load();
}
