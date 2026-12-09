// DOM helpers. Text is always set with textContent (no HTML parsing), so API data cannot inject markup.
import { t, statusLabel, errorText } from './i18n.js';

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function svgIcon(name, cls = 'ic') {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('class', cls);
  const use = document.createElementNS(ns, 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
}

export const mount = (target, ...nodes) => { const el = typeof target === 'string' ? document.querySelector(target) : target; el.replaceChildren(...nodes.flat()); return el; };
export const loading = (text) => h('div', { class: 'spinner', role: 'status' }, text || t('common.loading'));
export const empty = (text) => h('p', { class: 'empty' }, text);
export const badge = (code, portal) => h('span', { class: `badge s-${code}` }, statusLabel(code, portal));
export const recBadge = (level) => level ? h('span', { class: `badge r-${level}` }, t(`rec.${level}`)) : null;
export const kindBadge = (kind) => kind ? h('span', { class: `badge no-dot kind kind-${kind}` }, t(`kind.${kind}`)) : null;
export const chips = (items, cls = '') => h('ul', { class: 'chips' }, (items || []).map((x) => h('li', { class: `chip ${cls}` }, x)));

export function toast(message, kind = 'info') {
  const el = h('div', { class: `toast ${kind}` }, message);
  document.getElementById('toasts').append(el);
  setTimeout(() => el.remove(), 4500);
}
export const toastError = (err) => toast(errorText(err), 'error');

export function confirmAction(message) {
  const dlg = document.getElementById('confirm-dialog');
  document.getElementById('confirm-text').textContent = message;
  return new Promise((resolve) => {
    dlg.addEventListener('close', () => resolve(dlg.returnValue === 'ok'), { once: true });
    dlg.showModal();
  });
}

export function showFormError(form, err) {
  const box = form.querySelector('[data-error]');
  if (!box) return toastError(err);
  box.hidden = !err;
  if (err) box.textContent = errorText(err);
}

export function busy(button, on) {
  if (!button) return;
  button.disabled = on;
  button.setAttribute('aria-busy', on ? 'true' : 'false');
}

// Form <-> object. [data-list] = comma list, [data-num] = number or null, [data-int] = integer or null.
export function readForm(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name || el.type === 'file' || el.type === 'submit') continue;
    if (el.type === 'checkbox') out[el.name] = el.checked;
    else if (el.type === 'radio') { if (el.checked) out[el.name] = el.value; }
    else if (el.hasAttribute('data-list')) out[el.name] = el.value.split(/[,،]/).map((s) => s.trim()).filter(Boolean);
    else if (el.hasAttribute('data-num') || el.hasAttribute('data-int')) out[el.name] = el.value === '' ? null : Number(el.value);
    else out[el.name] = el.value;
  }
  return out;
}
export function fillForm(form, data) {
  for (const el of form.elements) {
    if (!el.name || !(el.name in data)) continue;
    const v = data[el.name];
    if (el.type === 'checkbox') el.checked = !!v;
    else if (Array.isArray(v)) el.value = v.join(', ');
    else el.value = v ?? '';
  }
}
