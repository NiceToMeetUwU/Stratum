// core/api.js — JSON client for /api/v1 (see docs/API.md).
//   api.get(path, params?, opts?) / api.post(path, body?, opts?) / api.patch(path, body, opts?)
//   api.del(path, opts?)
// Adds the /api/v1 prefix. The session lives in an HttpOnly cookie that scripts can't
// read (backend core/security.py); fetch sends it on same-origin requests. Every
// request carries `X-Requested-With: stratum`, which the server requires on
// cookie-authenticated writes (cross-site protection). `opts` is reserved.
// Non-2xx responses throw ApiError {status, detail}; network failures use status 0.

const BASE = '/api/v1';

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

/** FastAPI 422 returns detail as [{loc, msg, type}]; flatten it to one string. */
function detailToString(detail, fallback) {
  if (detail === undefined || detail === null || detail === '') return fallback;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map(function (d) {
        if (!d || typeof d !== 'object') return String(d);
        const loc = Array.isArray(d.loc) ? d.loc.filter(function (p) { return p !== 'body'; }).join('.') : '';
        return loc ? loc + ': ' + d.msg : String(d.msg);
      })
      .join('; ');
  }
  try {
    return JSON.stringify(detail);
  } catch (err) {
    return fallback;
  }
}

/** Builds "?a=1&b=2", skipping null / undefined / '' values. Arrays are comma-joined. */
function queryString(params) {
  if (!params) return '';
  const parts = [];
  Object.keys(params).forEach(function (k) {
    let v = params[k];
    if (v === null || v === undefined || v === '') return;
    if (Array.isArray(v)) v = v.join(',');
    parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(v));
  });
  return parts.length ? '?' + parts.join('&') : '';
}

async function request(method, path, opts) {
  const options = opts || {};
  const headers = { Accept: 'application/json', 'X-Requested-With': 'stratum' };
  const init = { method: method, headers: headers, credentials: 'same-origin' };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }

  let res;
  try {
    res = await fetch(BASE + path + queryString(options.params), init);
  } catch (err) {
    throw new ApiError(0, 'network error: ' + err.message);
  }

  let data = null;
  const text = await res.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch (err) {
      data = { detail: text };
    }
  }
  if (!res.ok) {
    throw new ApiError(res.status, detailToString(data && data.detail, res.statusText || 'HTTP ' + res.status));
  }
  return data;
}

function get(path, params) {
  return request('GET', path, { params: params });
}

function post(path, body) {
  return request('POST', path, { body: body === undefined ? {} : body });
}

function patch(path, body) {
  return request('PATCH', path, { body: body });
}

function del(path) {
  return request('DELETE', path, {});
}

/** ws(s)://host/api/v1{path} for WebSocket endpoints (the browser sends the session cookie). */
function wsUrl(path) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return proto + '//' + window.location.host + BASE + path;
}

export const api = { get, post, patch, del, wsUrl, ApiError };
export default api;
