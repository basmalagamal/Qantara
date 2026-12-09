import { api } from '../api.js';
import { t, num, money, pct, date } from '../i18n.js';
import { h, mount, loading, badge, chips, kindBadge, readForm, busy, toast, toastError, confirmAction, showFormError } from '../ui.js';
import { renderAnalysis, warnings } from '../components/analysis.js';

let sub;
const id = document.body.dataset.id;
const panel = (name) => document.querySelector(`[data-panel="${name}"]`);
const metric = (label, value, extra) => h('div', { class: 'metric' }, h('div', { class: 'label' }, label), h('div', { class: 'value' }, value), extra || null);
const noAnalysis = () => h('p', { class: 'empty' }, t('company.no_analysis'));

function condText(c) {
  const vars = { ...c };
  if ('coverage' in c) vars.pct = num(c.coverage * 100);
  if ('worst_margin_pct' in c) vars.pct = num(c.worst_margin_pct * 100, 1);
  if (c.missing) vars.items = c.missing.join(', ');
  if (c.required) vars.required = t(`complexity.${c.required}`);
  return t(`cond.${c.code}`, vars);
}

function historyPanel(a) {
  if (!a) return noAnalysis();
  if (!a.similar_projects.length) return h('p', { class: 'empty' }, t('company.no_similar'));
  return h('div', {}, h('h2', {}, t('company.similar_projects')),
    a.overrun_factor ? h('p', { class: 'muted' }, t('company.overrun', { f: num(a.overrun_factor, 2) })) : null,
    h('div', { class: 'table-wrap' }, h('table', {},
      h('thead', {}, h('tr', {}, ['company.h.name', 'company.h.industry', 'company.h.complexity', 'company.estimated_hours', 'company.actual_hours', 'company.h.duration_weeks', 'company.h.team_size', 'company.similarity', ''].map((k) => h('th', {}, k ? t(k) : '')))),
      h('tbody', {}, a.similar_projects.map((p) => h('tr', {},
        h('td', {}, p.name), h('td', {}, p.industry || '—'), h('td', {}, p.complexity ? t(`complexity.${p.complexity}`) : '—'),
        h('td', { class: 'num' }, num(p.estimated_hours)), h('td', { class: 'num' }, num(p.actual_hours)),
        h('td', { class: 'num' }, num(p.duration_weeks)), h('td', { class: 'num' }, num(p.team_size)),
        h('td', { class: 'num' }, num(p.similarity, 3)), h('td', {}, kindBadge(p.data_kind))))))));
}

function estimatePanel(a) {
  if (!a) return noAnalysis();
  const e = a.estimate;
  if (!e) return h('div', {}, warnings(a.warnings));
  const alt = (a.alternatives || []).map((x) => h('li', {}, `${t(`company.method.${x.method}`)}: ${num(x.hours.expected)} ${t('common.hours')} (${num(x.hours.optimistic)}–${num(x.hours.pessimistic)})`));
  return h('div', {},
    warnings(a.warnings),
    h('div', { class: 'card-head' }, h('h2', {}, t('company.tab_estimate')), h('div', {}, kindBadge(e.data_kind), ' ', h('span', { class: 'badge no-dot' }, t(`confidence.${e.confidence}`)))),
    h('p', { class: 'muted' }, `${t('company.method')}: ${t(`company.method.${e.method}`)} — ${e.basis}`),
    h('div', { class: 'metrics section' },
      metric(t('company.optimistic'), `${num(e.hours.optimistic)} h`), metric(t('company.expected'), `${num(e.hours.expected)} h`),
      metric(t('company.pessimistic'), `${num(e.hours.pessimistic)} h`),
      metric(t('company.duration'), e.duration_weeks ? `${num(e.duration_weeks, 1)} ${t('common.weeks')}` : t('common.not_available')),
      metric(t('company.team_size'), e.team_size ? `${num(e.team_size)} ${t('common.people')}` : t('common.not_available'))),
    h('dl', { class: 'kv section' },
      h('dt', {}, t('analysis.technologies')), h('dd', {}, chips(a.required_technologies)),
      h('dt', {}, t('analysis.capabilities')), h('dd', {}, chips(a.required_capabilities)),
      h('dt', {}, t('analysis.complexity')), h('dd', {}, a.complexity ? t(`complexity.${a.complexity}`) : '—')),
    e.epics ? h('details', { class: 'section' }, h('summary', {}, t('company.epics')), h('ul', { class: 'req-list' }, e.epics.map((x) => h('li', {}, `${x.title} — ${num(x.expected_hours)} h`)))) : null,
    a.risks.length ? h('div', { class: 'section' }, h('h3', {}, t('company.risks')), h('ul', { class: 'req-list' }, a.risks.map((r) => h('li', {}, r)))) : null,
    a.assumptions.length ? h('div', { class: 'section' }, h('h3', {}, t('company.assumptions')), h('ul', { class: 'req-list' }, a.assumptions.map((r) => h('li', {}, r)))) : null,
    alt.length ? h('div', { class: 'section' }, h('h3', {}, t('company.alternatives')), h('ul', { class: 'req-list' }, alt)) : null);
}

function heatClass(m, target) { return m < 0 ? 'bad' : m < target ? 'warn' : 'good'; }

function financePanel(a) {
  if (!a) return noAnalysis();
  const f = a.financials;
  if (!f) return h('div', {}, warnings(a.warnings));
  const cur = f.cost_currency;
  const rng = (r) => `${money(r.low)} / ${money(r.expected)} / ${money(r.high)}`;
  const fxRates = [...new Set(f.fx_scenarios.map((c) => c.fx_rate))];
  const payrolls = [...new Set(f.fx_scenarios.map((c) => c.payroll_increase))];
  const cell = (fx, p) => f.fx_scenarios.find((c) => c.fx_rate === fx && c.payroll_increase === p);
  return h('div', {},
    h('div', { class: 'card-head' }, h('h2', {}, t('company.tab_finance')),
      h('div', {}, kindBadge('computed'), ' ', h('span', { class: `badge no-dot ${f.assumptions_status === 'verified' ? 'kind-historical_actual' : 'kind-demo_sample'}` }, t(`company.assumptions_status.${f.assumptions_status}`)))),
    f.assumptions_status !== 'verified' ? h('p', { class: 'alert' }, t('warn.cost_assumptions_unverified')) : null,
    h('div', { class: 'metrics section' },
      metric(t('company.delivery_cost'), money(f.delivery_cost, cur), h('div', { class: 'muted' }, money(f.delivery_cost_usd))),
      metric(t('company.suggested_price'), money(f.suggested_price_usd)),
      metric(t('company.expected_profit'), f.expected_profit === null ? '—' : money(f.expected_profit, cur)),
      metric(t('company.expected_margin'), pct(f.expected_margin_pct)),
      metric(t('company.break_even_fx'), num(f.break_even_fx, 2))),
    h('div', { class: 'table-wrap section' }, h('table', {},
      h('thead', {}, h('tr', {}, h('th', {}, ''), h('th', {}, t('company.price_range')))),
      h('tbody', {},
        h('tr', {}, h('td', {}, t('company.min_price')), h('td', { class: 'num' }, rng(f.minimum_price_usd))),
        h('tr', {}, h('td', {}, t('company.break_even')), h('td', { class: 'num' }, rng(f.break_even_price_usd)))))),
    h('h3', {}, `${t('company.fx_scenarios')} — ${money(f.evaluated_price_usd)}`),
    h('div', { class: 'table-wrap' }, h('table', { class: 'heat' },
      h('thead', {}, h('tr', {}, h('th', {}, t('company.fx_rate')), payrolls.map((p) => h('th', {}, t('company.payroll', { p: num(p * 100) }))))),
      h('tbody', {}, fxRates.map((fx) => h('tr', {}, h('th', {}, num(fx, 2)),
        payrolls.map((p) => { const c = cell(fx, p); return h('td', { class: heatClass(c.margin_pct, f.target_margin) }, pct(c.margin_pct)); })))))),
    h('p', { class: 'muted' }, `${t('company.c.target_margin')}: ${pct(f.target_margin, 0)} · ${t('company.c.fx_rate')}: ${num(f.fx_rate, 2)} · ${t('company.c.payroll_increase')}: ${pct(f.payroll_increase, 0)}`),
    f.warnings.length ? h('ul', { class: 'req-list muted' }, f.warnings.map((w) => h('li', {}, w))) : null);
}

function decisionPanel(a) {
  const r = a && a.recommendation;
  const decided = sub.status === 'offer_submitted' || sub.status === 'declined';
  const parts = [];
  if (r) {
    parts.push(h('div', { class: 'rec section' },
      h('span', { class: `rec-level r-${r.level}` }, t(`rec.${r.level}`)),
      h('p', { class: 'muted' }, t('company.advisory')),
      [...r.hard, ...r.soft].length ? h('ul', { class: 'req-list' }, [...r.hard.map((c) => h('li', { class: 'gaps' }, condText(c))), ...r.soft.map((c) => h('li', {}, condText(c)))]) : null,
      h('details', {}, h('summary', {}, t('company.rec_rule')), h('p', { class: 'muted' }, r.rule))));
  } else parts.push(noAnalysis());
  parts.push(h('h2', {}, t('company.decision')));
  if (decided) {
    parts.push(h('p', { class: 'alert info' }, t('company.decided')), badge(sub.status, 'company'));
    if (sub.offer) parts.push(h('dl', { class: 'kv' }, h('dt', {}, t('client.price')), h('dd', {}, money(sub.offer.price, sub.offer.currency)),
      h('dt', {}, t('client.duration')), h('dd', {}, `${sub.offer.duration_weeks} ${t('common.weeks')}`), h('dt', {}, t('client.message')), h('dd', {}, sub.offer.message || '—')));
    return parts;
  }
  const f = a && a.financials; const e = a && a.estimate;
  const offerForm = h('form', { class: 'form grid-2', novalidate: true },
    h('label', {}, t('company.offer_price'), h('input', { type: 'number', name: 'price', min: '1', step: '1', required: true, 'data-num': true, value: f && f.suggested_price_usd ? f.suggested_price_usd : null })),
    h('label', {}, t('company.currency'), h('input', { name: 'currency', value: 'USD', maxlength: '3', pattern: '[A-Z]{3}' })),
    h('label', {}, t('client.duration') + ` (${t('common.weeks')})`, h('input', { type: 'number', name: 'duration_weeks', min: '1', required: true, 'data-int': true, value: e && e.duration_weeks ? Math.ceil(e.duration_weeks) : null })),
    h('label', {}, t('client.team'), h('input', { type: 'number', name: 'team_size', min: '1', 'data-int': true, value: e && e.team_size ? e.team_size : null })),
    h('label', {}, t('client.valid_until'), h('input', { type: 'date', name: 'valid_until' })),
    h('label', { class: 'span-2' }, t('company.offer_message'), h('textarea', { name: 'message', rows: '3', maxlength: '4000' })),
    h('p', { class: 'form-error span-2', 'data-error': true, hidden: true }),
    h('div', { class: 'form-actions span-2' }, h('button', { class: 'btn btn-primary', type: 'submit' }, t('company.submit_offer'))));
  offerForm.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const body = readForm(offerForm);
    if (!body.valid_until) delete body.valid_until;
    if (!(await confirmAction(t('company.confirm_offer')))) return;
    try { sub = await api(`/company/submissions/${id}/offer`, { method: 'POST', body }); toast(t('company.offer_sent'), 'success'); draw(); }
    catch (err) { showFormError(offerForm, err); }
  });
  const declineForm = h('form', { class: 'form', novalidate: true },
    h('label', {}, t('company.decline_note'), h('textarea', { name: 'note', rows: '2', maxlength: '4000' })),
    h('div', { class: 'form-actions' }, h('button', { class: 'btn btn-danger', type: 'submit' }, t('company.decline'))));
  declineForm.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!(await confirmAction(t('company.confirm_decline')))) return;
    try { sub = await api(`/company/submissions/${id}/decline`, { method: 'POST', body: readForm(declineForm) }); toast(t('company.declined_ok'), 'success'); draw(); }
    catch (err) { toastError(err); }
  });
  parts.push(offerForm, h('hr'), declineForm);
  return parts;
}

function draw() {
  const a = sub.company_analysis;
  document.getElementById('p-title').textContent = sub.title;
  document.getElementById('p-from').textContent = `${t('company.from', { name: sub.from })} · ${t('company.received')}: ${date(sub.received_at)}`;
  mount('#p-status', badge(sub.status, 'company'));
  document.getElementById('analyze-btn').textContent = a ? t('company.rerun_analysis') : t('company.run_analysis');
  mount(panel('scope'), renderAnalysis(sub.rfp_analysis),
    sub.client_ai_consent ? null : h('p', { class: 'alert info' }, t('warn.client_no_ai_consent')),
    sub.has_document ? h('a', { class: 'btn btn-ghost btn-sm', href: `/api/v1/projects/${sub.project_id}/document` }, t('common.download_document')) : null,
    h('details', {}, h('summary', {}, 'RFP'), h('pre', { class: 'muted' }, sub.rfp_text)));
  mount(panel('history'), historyPanel(a));
  mount(panel('estimate'), estimatePanel(a));
  mount(panel('finance'), financePanel(a));
  mount(panel('decision'), decisionPanel(a));
}

function wireTabs() {
  document.querySelectorAll('.tab').forEach((tab) => tab.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach((x) => { x.classList.toggle('active', x === tab); x.setAttribute('aria-selected', x === tab ? 'true' : 'false'); });
    document.querySelectorAll('.tab-panel').forEach((p) => { p.hidden = p.dataset.panel !== tab.dataset.tab; });
  }));
}

export async function init() {
  wireTabs();
  const form = document.getElementById('analyze-form');
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const raw = new FormData(form);
    const body = { ai_consent: form.ai_consent.checked };
    if (raw.get('hours_override')) body.hours_override = Number(raw.get('hours_override'));
    if (raw.get('price_usd')) body.price_usd = Number(raw.get('price_usd'));
    const btn = document.getElementById('analyze-btn');
    busy(btn, true);
    ['history', 'estimate', 'finance', 'decision'].forEach((p) => mount(panel(p), loading(t('company.analyzing'))));
    try { sub = await api(`/company/submissions/${id}/analyze`, { method: 'POST', body }); }
    catch (err) { toastError(err); }
    busy(btn, false); draw();
  });
  try { sub = await api(`/company/submissions/${id}`); draw(); }
  catch (err) { mount(panel('scope'), h('p', { class: 'empty' }, t('err.not_found'))); toastError(err); }
}
