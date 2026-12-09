import { api } from '../api.js';
import { t, date } from '../i18n.js';
import { h, mount, badge, empty, toastError } from '../ui.js';

export async function init() {
  try {
    const rows = await api('/client/projects');
    if (!rows.length) return mount('#projects-list', empty(t('client.no_projects')));
    mount('#projects-list', h('ul', { class: 'list' }, rows.map((p) => h('li', { class: 'list-item' },
      h('div', { class: 'grow' }, h('a', { class: 'title', href: `/client/projects/${p.id}` }, p.title),
        h('div', { class: 'muted' }, `${date(p.created_at)} · ${t('client.sent_count', { n: p.submissions })}`)),
      p.complexity ? h('span', { class: 'badge no-dot' }, t(`complexity.${p.complexity}`)) : null,
      badge(p.status),
      p.offers ? h('a', { class: 'btn btn-ghost btn-sm', href: `/client/projects/${p.id}/compare` }, t('client.compare_offers')) : null))));
  } catch (err) { toastError(err); }
}
