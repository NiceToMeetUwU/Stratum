// core/api.js — JSON client for /api/v1 (see docs/API.md).
//   api.get(path, params?, opts?) / api.post(path, body?, opts?) / api.patch(path, body, opts?)
//   api.del(path, opts?)
// Adds the /api/v1 prefix and the Bearer token from the store.
// opts.token (optional) sends that token instead of the stored one; session uses it
// to load a new account's profile before switching the store over to it.
// Non-2xx responses throw ApiError {status, detail}; network failures use status 0.

import { store } from './store.js';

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
  const headers = { Accept: 'application/json' };
  const token = options.token !== undefined ? options.token : store.get().token;
  if (token) headers.Authorization = 'Bearer ' + token;
  const init = { method: method, headers: headers };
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

function withToken(opts, init) {
  if (opts && opts.token !== undefined) init.token = opts.token;
  return init;
}

function get(path, params, opts) {
  return request('GET', path, withToken(opts, { params: params }));
}

function post(path, body, opts) {
  return request('POST', path, withToken(opts, { body: body === undefined ? {} : body }));
}

function patch(path, body, opts) {
  return request('PATCH', path, withToken(opts, { body: body }));
}

function del(path, opts) {
  return request('DELETE', path, withToken(opts, {}));
}

/** ws(s)://host/api/v1{path}?token=… for WebSocket endpoints. */
function wsUrl(path) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const token = store.get().token || '';
  const sep = path.indexOf('?') >= 0 ? '&' : '?';
  return proto + '//' + window.location.host + BASE + path + sep + 'token=' + encodeURIComponent(token);
}

export const api = { get, post, patch, del, wsUrl, ApiError };
export default api;
