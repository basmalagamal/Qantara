// fetch() wrapper: same-origin cookies, CSRF header on every call, errors carry a stable code.
export class ApiError extends Error {
  constructor(status, code, fields = []) { super(code); this.status = status; this.code = code; this.fields = fields; }
}

export async function api(path, { method = 'GET', body, form } = {}) {
  const headers = { 'X-Qantara-CSRF': '1', Accept: 'application/json' };
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  let res;
  try {
    res = await fetch(`/api/v1${path}`, { method, headers, body: payload, credentials: 'same-origin' });
  } catch {
    throw new ApiError(0, 'network');
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith('/auth/')) { window.location.assign('/login'); }
    const detail = data && data.detail;
    if (Array.isArray(detail)) throw new ApiError(res.status, 'validation', detail);
    throw new ApiError(res.status, typeof detail === 'string' ? detail : 'generic');
  }
  return data;
}
