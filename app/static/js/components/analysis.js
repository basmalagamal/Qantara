import { t } from '../i18n.js';
import { h, chips, kindBadge } from '../ui.js';

export const warnings = (codes) => (codes || []).filter((c) => c).map((c) => h('p', { class: 'alert' }, t(`warn.${c}`)));

export function renderAnalysis(a, { compact = false } = {}) {
  if (!a) return h('p', { class: 'muted' }, t('common.loading'));
  const reqs = a.requirements || [];
  const shown = compact ? reqs.slice(0, 6) : reqs;
  return h('div', { class: 'analysis' },
    h('div', { class: 'card-head' }, h('h2', {}, t('analysis.title')),
      h('div', {}, kindBadge(a.data_kind), ' ', h('span', { class: 'badge no-dot' }, t(`confidence.${a.confidence}`)))),
    warnings(a.warnings),
    h('div', { class: 'section' }, h('h3', {}, t('analysis.summary')), h('p', {}, a.summary)),
    h('dl', { class: 'kv section' },
      h('dt', {}, t('analysis.complexity')), h('dd', { title: a.complexity_reason }, t(`complexity.${a.complexity}`)),
      h('dt', {}, t('analysis.scope')), h('dd', {}, `${t(`size.${a.estimated_scope.size}`)} · ${t('analysis.scope_basis', { n: a.estimated_scope.requirement_count, d: a.estimated_scope.deliverable_count })}`),
      h('dt', {}, t('analysis.industry')), h('dd', {}, a.industry || t('common.unknown')),
      h('dt', {}, t('analysis.technologies')), h('dd', {}, a.technologies.length ? chips(a.technologies) : t('common.none')),
      h('dt', {}, t('analysis.capabilities')), h('dd', {}, a.capabilities.length ? chips(a.capabilities) : t('common.none'))),
    h('details', { open: !compact || null, class: 'section' },
      h('summary', {}, `${t('analysis.requirements')} (${reqs.length})`),
      h('ol', { class: 'req-list' }, shown.map((r) => h('li', {}, r.text, ' ', h('span', { class: 'ref' }, `[${r.ref}]`))))),
    a.deliverables.length ? h('details', { class: 'section' }, h('summary', {}, `${t('analysis.deliverables')} (${a.deliverables.length})`),
      h('ul', { class: 'req-list' }, a.deliverables.map((d) => h('li', {}, d)))) : null,
    h('p', { class: 'muted' }, t('analysis.no_hours_note')));
}
