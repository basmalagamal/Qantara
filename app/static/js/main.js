// Entry point: shared behaviour, then the module for this page (chosen by <body data-page> and role).
import { api } from './api.js';

document.addEventListener('click', async (e) => {
  const el = e.target.closest('[data-action]');
  if (!el) return;
  if (el.dataset.action === 'toggle-nav') document.body.classList.toggle('nav-open');
  if (el.dataset.action === 'logout') {
    try { await api('/auth/logout', { method: 'POST' }); } finally { window.location.assign('/login'); }
  }
});

const { page, role } = document.body.dataset;
const modules = {
  login: './pages/auth.js', register: './pages/auth.js',
  'client:home': './pages/client-home.js', 'client:projects': null, 'client:proposals': './pages/client-proposals.js',
  'company:dashboard': './pages/company-dashboard.js', 'company:proposals': null,
  'company:offers': './pages/company-offers.js', 'company:history': './pages/company-history.js',
  'company:analytics': './pages/company-analytics.js', 'company:profile': './pages/company-profile.js',
  'company:settings': './pages/company-settings.js',
};
function pick() {
  const id = document.body.dataset.id;
  if (role === 'client' && page === 'projects') return id ? (document.getElementById('compare') ? './pages/client-compare.js' : './pages/client-project.js') : './pages/client-projects.js';
  if (role === 'client' && page === 'proposals' && id) return './pages/client-compare.js';
  if (role === 'company' && page === 'proposals') return id ? './pages/company-proposal.js' : './pages/company-proposals.js';
  return modules[`${role}:${page}`] || modules[page];
}
const mod = pick();
if (mod) import(mod).then((m) => m.init && m.init());
