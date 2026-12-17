// core/dom.js — small DOM helpers. Use h() / textContent for user content;
// never put unescaped user text into innerHTML.
//
//   h('button', { class: 'btn', 'on:click': fn, disabled: true }, 'OK')
//   h('div', { style: { color: 'red' }, dataset: { id: 'x' } }, [child1, null, 'text'])

const PROP_ATTRS = { value: true, checked: true, selected: true, indeterminate: true };

function setAttr(el, name, value) {
  if (value === null || value === undefined || value === false) return;
  if (name === 'class' || name === 'className') {
    el.className = Array.isArray(value) ? value.filter(Boolean).join(' ') : value;
  } else if (name === 'style') {
    if (typeof value === 'string') el.style.cssText = value;
    else {
      Object.keys(value).forEach(function (k) {
        if (k.indexOf('--') === 0) el.style.setProperty(k, value[k]);
        else el.style[k] = value[k];
      });
    }
  } else if (name === 'dataset') {
    Object.keys(value).forEach(function (k) {
      if (value[k] !== null && value[k] !== undefined) el.dataset[k] = value[k];
    });
  } else if (name.indexOf('on:') === 0) {
    el.addEventListener(name.slice(3), value);
  } else if (PROP_ATTRS[name]) {
    el[name] = value; // live property (also correct after user edits)
  } else if (value === true) {
    el.setAttribute(name, '');
  } else {
    el.setAttribute(name, String(value));
  }
}

function append(el, child) {
  if (child === null || child === undefined || child === false || child === true) return;
  if (Array.isArray(child)) {
    child.forEach(function (c) { append(el, c); });
  } else if (child instanceof Node) {
    el.appendChild(child);
  } else {
    el.appendChild(document.createTextNode(String(child)));
  }
}

/** Create an element. Children may be strings, numbers, nodes, arrays, or null. */
export function h(tag, attrs) {
  const el = document.createElement(tag);
  if (attrs) {
    // Apply `value`/`checked` last: an <input type="range"> clamps `value` to the
    // current min/max, so setting it before `max` would silently truncate it.
    const names = Object.keys(attrs);
    const late = names.filter(function (n) { return n === 'value' || n === 'checked'; });
    names.filter(function (n) { return late.indexOf(n) === -1; }).concat(late).forEach(function (name) {
      setAttr(el, name, attrs[name]);
    });
  }
  for (let i = 2; i < arguments.length; i++) append(el, arguments[i]);
  return el;
}

const ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

/** Escape a string for safe use inside HTML markup. */
export function esc(str) {
  return String(str === null || str === undefined ? '' : str).replace(/[&<>"']/g, function (c) {
    return ESC_MAP[c];
  });
}

/** Remove all children. Returns the element. */
export function clear(el) {
  while (el && el.firstChild) el.removeChild(el.firstChild);
  return el;
}

export function qs(selector, root) {
  return (root || document).querySelector(selector);
}

export function qsa(selector, root) {
  return Array.from((root || document).querySelectorAll(selector));
}

export const dom = { h, esc, clear, qs, qsa };
export default dom;
