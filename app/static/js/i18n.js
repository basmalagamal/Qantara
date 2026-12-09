// UI strings come from app/i18n/<lang>.json, embedded by the server as a JSON data block.
const table = JSON.parse(document.getElementById('i18n-data')?.textContent || '{}');
export const lang = document.body.dataset.lang || 'en';
const locale = lang === 'ar' ? 'ar-EG' : 'en-US';

export function t(key, vars = {}) {
  const text = table[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? `{${k}}`));
}
export const has = (key) => key in table;
export function statusLabel(code, portal = 'client') {
  const special = `status_${portal}.${code}`;
  return has(special) ? t(special) : t(`status.${code}`);
}
export function num(x, digits = 0) {
  if (x === null || x === undefined || Number.isNaN(x)) return t('common.not_available');
  return new Intl.NumberFormat(locale, { maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(x);
}
export function money(x, currency = 'USD') {
  if (x === null || x === undefined) return t('common.not_available');
  try { return new Intl.NumberFormat(locale, { style: 'currency', currency, maximumFractionDigits: 0 }).format(x); }
  catch { return `${num(x)} ${currency}`; }
}
export const pct = (x, digits = 1) => (x === null || x === undefined ? t('common.not_available') : `${num(x * 100, digits)}%`);
export function date(iso) {
  if (!iso) return '';
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(new Date(iso));
}
export function errorText(err) {
  const code = err && err.code;
  return has(`err.${code}`) ? t(`err.${code}`) : t('err.generic');
}
