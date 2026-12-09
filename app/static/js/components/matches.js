import { api } from '../api.js';
import { t, num, date } from '../i18n.js';
import { h, mount, chips, kindBadge, confirmAction, toast, toastError, busy } from '../ui.js';

function reasonText(r) {
  const items = (r.matched || r.items || []).join(', ');
  const vars = { ...r, n: (r.matched || []).length, items };
  if (r.level) vars.level = t(`complexity.${r.level}`);
  if (r.required) vars.required = t(`complexity.${r.required}`);
  return t(`${r.code in { tech_coverage: 1, capability_coverage: 1, domain_match: 1, similar_history: 1, complexity_delivered: 1 } ? 'reason' : 'gap'}.${r.code}`, vars);
}

function card(m, { selectable, selected, onToggle, sent }) {
  const rows = Object.entries(m.breakdown).map(([k, v]) =>
    h('div', { class: 'row' }, h('span', {}, `${t(`match.comp.${k}`)} (${num(v.weight * 100)}%)`),
      h('div', { class: 'bar' }, h('span', { style: null, dataset: { w: v.score } })), h('span', {}, `${num(v.score * 100)}%`)));
  const el = h('article', { class: `match-card${selected ? ' selected' : ''}` },
    h('h3', {}, m.company_name), m.is_demo ? h('span', { class: 'badge no-dot kind-demo_sample' }, t('common.demo')) : null,
    h('span', { class: 'score' }, t('match.score', { score: num(m.score, 1) })),
    m.reasons.length ? h('ul', { class: 'reasons' }, m.reasons.map((r) => h('li', {}, reasonText(r)))) : null,
    m.gaps.length ? h('ul', { class: 'gaps' }, m.gaps.map((g) => h('li', {}, reasonText(g)))) : null,
    h('details', {}, h('summary', {}, t('match.breakdown')), h('div', { class: 'breakdown' }, rows)),
    m.relevant_experience.length ? h('details', {}, h('summary', {}, t('match.experience')),
      h('ul', { class: 'reasons' }, m.relevant_experience.map((e) => h('li', {},
        e.name || t('match.confidential'), e.industry ? ` · ${e.industry}` : '', ' ', kindBadge(e.data_kind))))) : null,
    sent ? h('span', { class: 'badge s-sent' }, t('client.already_sent'))
      : selectable ? h('button', { class: `btn ${selected ? 'btn-primary' : 'btn-ghost'}`, type: 'button', onclick: onToggle, 'aria-pressed': selected ? 'true' : 'false' },
        selected ? t('client.selected') : t('client.select')) : null);
  // Bar widths set via CSSOM (CSP forbids inline style attributes, not style properties set from script).
  el.querySelectorAll('.bar > span').forEach((s) => { s.style.inlineSize = `${Math.round(Number(s.dataset.w) * 100)}%`; });
  return el;
}

export function renderMatches(target, project, { onSent } = {}) {
  const data = project.matches || { matches: [], notes: [] };
  const sentIds = new Set((project.submissions || []).map((s) => s.company_id));
  const selected = new Set();
  const notes = (data.notes || []).map((n) => h('p', { class: 'alert info' }, t(`note.${n.code}`, { ...n, min: data.min_score })));
  const draw = () => {
    const open = data.matches.filter((m) => !sentIds.has(m.company_id));
    const sendBtn = h('button', { class: 'btn btn-primary', type: 'button', disabled: selected.size === 0 }, t('client.send_selected', { n: selected.size }));
    sendBtn.addEventListener('click', async () => {
      if (!selected.size) return toast(t('err.select_one'), 'error');
      const names = data.matches.filter((m) => selected.has(m.company_id)).map((m) => m.company_name).join(', ');
      if (!(await confirmAction(t('client.confirm_send', { names })))) return;
      busy(sendBtn, true);
      try {
        const subs = await api(`/client/projects/${project.id}/submissions`, { method: 'POST', body: { company_ids: [...selected] } });
        toast(t('client.sent_ok', { n: subs.length }), 'success');
        subs.forEach((s) => { sentIds.add(s.company_id); project.submissions.push(s); });
        selected.clear();
        draw();
        onSent && onSent(subs);
      } catch (err) { toastError(err); busy(sendBtn, false); }
    });
    mount(target,
      notes,
      data.matches.length ? h('div', { class: 'match-grid' }, data.matches.map((m) => card(m, {
        selectable: true, sent: sentIds.has(m.company_id), selected: selected.has(m.company_id),
        onToggle: () => { selected.has(m.company_id) ? selected.delete(m.company_id) : selected.add(m.company_id); draw(); },
      }))) : h('p', { class: 'empty' }, t('match.none')),
      h('p', { class: 'muted' }, t('match.formula', { min: data.min_score })),
      open.length ? h('div', { class: 'send-bar' }, sendBtn) : null);
  };
  draw();
}

export function submissionsTable(subs) {
  if (!subs.length) return h('p', { class: 'empty' }, t('client.no_submission'));
  return h('div', { class: 'table-wrap' }, h('table', {},
    h('thead', {}, h('tr', {}, [t('client.company'), t('client.match'), t('client.sent_at'), t('client.updated'), ''].map((x) => h('th', {}, x)))),
    h('tbody', {}, subs.map((s) => h('tr', {},
      h('td', {}, s.company_name), h('td', {}, `${num(s.match_score, 1)}%`),
      h('td', {}, date(s.sent_at)), h('td', {}, date(s.updated_at)),
      h('td', {}, h('span', { class: `badge s-${s.status}` }, t(`status.${s.status}`))))))));
}
