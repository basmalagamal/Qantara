import { api } from '../api.js';
import { readForm, showFormError, busy } from '../ui.js';

const home = (me) => window.location.assign(me.role === 'client' ? '/client' : '/company');

export function init() {
  const login = document.getElementById('login-form');
  const register = document.getElementById('register-form');
  if (login) login.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = login.querySelector('[type=submit]');
    busy(btn, true); showFormError(login, null);
    try { home(await api('/auth/login', { method: 'POST', body: readForm(login) })); }
    catch (err) { showFormError(login, err); busy(btn, false); }
  });
  if (register) {
    const sync = () => {
      const role = register.querySelector('input[name=role]:checked').value;
      register.querySelectorAll('[data-for-role]').forEach((el) => { el.hidden = el.dataset.forRole !== role; });
    };
    register.addEventListener('change', sync); sync();
    register.addEventListener('submit', async (e) => {
      e.preventDefault();
      const btn = register.querySelector('[type=submit]');
      const body = readForm(register);
      if (body.role === 'client') delete body.company_name; else delete body.organization;
      if (!body.company_name) delete body.company_name;
      busy(btn, true); showFormError(register, null);
      try { home(await api('/auth/register', { method: 'POST', body })); }
      catch (err) { showFormError(register, err); busy(btn, false); }
    });
  }
}
