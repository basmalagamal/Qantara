import { api } from '../api.js';
import { t } from '../i18n.js';
import { h, mount, loading, showFormError, busy, svgIcon } from '../ui.js';
import { renderMatches } from '../components/matches.js';

function wireDropzone(form) {
  const zone = document.getElementById('dropzone');
  const input = form.querySelector('input[type=file]');
  const name = document.getElementById('file-name');
  const show = () => { name.textContent = input.files[0] ? input.files[0].name : ''; };
  input.addEventListener('change', show);
  ['dragenter', 'dragover'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add('drag'); }));
  ['dragleave', 'drop'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove('drag'); }));
  zone.addEventListener('drop', (e) => { if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; show(); } });
}

export function latestStatus(sub, title) {
  if (!sub) return h('p', { class: 'muted' }, t('client.no_submission'));
  return h('div', { class: 'status-done' }, h('span', { class: 'ok' }, svgIcon('check')),
    h('div', { class: 'grow' }, h('strong', {}, t(`status.${sub.status}`)), h('p', { class: 'muted' }, t('client.latest_sent', { title, company: sub.company_name }))),
    h('a', { class: 'link-arrow', href: `/client/projects/${sub.project_id}` }, t('client.view_details')));
}

async function loadStatus() {
  try {
    const d = await api('/client/dashboard');
    const s = d.latest_submission;
    const proj = s && d.recent_projects.find((p) => p.id === s.project_id);
    mount('#latest-status', latestStatus(s, proj ? proj.title : ''));
  } catch { mount('#latest-status', h('p', { class: 'muted' }, t('err.generic'))); }
}

export function init() {
  const form = document.getElementById('rfp-form');
  wireDropzone(form);
  loadStatus();
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = form.querySelector('[type=submit]');
    const fd = new FormData();
    fd.append('title', form.elements.namedItem('title').value.trim());
    fd.append('ai_consent', form.elements.namedItem('ai_consent').checked ? 'true' : 'false');
    const file = form.elements.namedItem('file').files[0];
    if (file) fd.append('file', file);
    else fd.append('text', form.elements.namedItem('text').value);
    showFormError(form, null); busy(btn, true);
    const section = document.getElementById('matches-section');
    section.hidden = false;
    mount('#matches', loading(t('client.analyzing')));
    try {
      const project = await api('/client/projects', { method: 'POST', form: fd });
      document.getElementById('matches-link').href = `/client/projects/${project.id}`;
      renderMatches(document.getElementById('matches'), project, { onSent: loadStatus });
      form.reset(); document.getElementById('file-name').textContent = '';
    } catch (err) { section.hidden = true; showFormError(form, err); }
    busy(btn, false);
  });
}
