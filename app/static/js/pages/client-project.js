import { api } from '../api.js';
import { t } from '../i18n.js';
import { h, mount, loading, toastError, confirmAction, busy } from '../ui.js';
import { renderAnalysis } from '../components/analysis.js';
import { renderMatches, submissionsTable } from '../components/matches.js';

let project;
function draw() {
  document.getElementById('project-title').textContent = project.title;
  const actions = [];
  if (project.has_document) actions.push(h('a', { class: 'btn btn-ghost btn-sm', href: `/api/v1/projects/${project.id}/document` }, t('common.download_document')));
  if (project.submissions.some((s) => s.offer)) actions.push(h('a', { class: 'btn btn-primary btn-sm', href: `/client/projects/${project.id}/compare` }, t('client.compare_offers')));
  if (!project.submissions.length) {
    const re = h('button', { class: 'btn btn-ghost btn-sm', type: 'button' }, t('client.reanalyze'));
    re.addEventListener('click', async () => {
      const consent = await confirmAction(t('client.consent_text') + '\n\n' + t('client.consent_label') + '?');
      busy(re, true); mount('#analysis', loading(t('client.analyzing')));
      try { project = await api(`/client/projects/${project.id}/analyze`, { method: 'POST', body: { ai_consent: consent } }); }
      catch (err) { toastError(err); }
      draw();
    });
    actions.push(re);
  }
  mount('#project-actions', actions);
  mount('#analysis', renderAnalysis(project.analysis));
  renderMatches(document.getElementById('matches'), project, { onSent: () => mount('#submissions', submissionsTable(project.submissions)) });
  mount('#submissions', submissionsTable(project.submissions));
}

export async function init() {
  const id = document.body.dataset.id;
  try { project = await api(`/client/projects/${id}`); draw(); }
  catch (err) { mount('#analysis', h('p', { class: 'empty' }, t('err.not_found'))); toastError(err); }
}
