// features/session/signin.js — the sign-in pieces shared by the sign-in wall (wall.js)
// and the account panel (account.js): the sign-in / sign-up form (username and
// password; any password, the empty one included; "I'm a shop owner" when creating an
// account), the language switch and, in demo mode only, the small "Admin sign-in"
// picker of the demo accounts (wall.js puts it in the corner). Callers get onDone()
// after a successful sign-in.

import { setLang, getLang } from '../../core/i18n.js';

// English first (default). `script` is the BCP 47 tag used to name the language in
// its own script (Intl.DisplayNames), so a reader can find it whatever the UI language.
const LANG_OPTIONS = [
  { id: 'en', script: 'en' },
  { id: 'zh-TW', script: 'zh-Hant' },
  { id: 'ja', script: 'ja' },
];

/** The language's own name ("English", Traditional Chinese in its own script), or null. */
function nativeLanguageName(tag) {
  try {
    if (typeof Intl === 'object' && typeof Intl.DisplayNames === 'function') {
      const name = new Intl.DisplayNames([tag], { type: 'language' }).of(tag);
      if (name && name !== tag) return name.charAt(0).toUpperCase() + name.slice(1);
    }
  } catch (err) {
    /* older browser: fall back to the translated name */
  }
  return null;
}

/** actions: {login(username, pw), signup(username, pw, name, shopOwner), switchAccount(userId)}
 * → {authForm, adminSignIn, languageSection} */
export function createSignIn(ctx, actions) {
  const h = ctx.dom.h;
  const t = ctx.t;

  /** opts: {accounts} from /auth/config: whether "create account" is offered. */
  function authForm(onDone, initialMode, opts) {
    let mode = opts.accounts ? initialMode : 'login'; // 'login' | 'signup'
    const name = h('input', { type: 'text', class: 'input', maxlength: 40, autocomplete: 'nickname', placeholder: t('session.auth.namePlaceholder') });
    const username = h('input', { type: 'text', class: 'input', maxlength: 30, autocomplete: 'username',
      autocapitalize: 'none', spellcheck: 'false', required: true });
    const password = h('input', { type: 'password', class: 'input', maxlength: 128 });
    const shopOwner = h('input', { type: 'checkbox', class: 'switch-input' });
    const nameField = h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.name')), name);
    const shopField = h('label', { class: 'switch session-shop-owner' },
      shopOwner, h('span', { class: 'switch-track' }), h('span', { class: 'switch-label' }, t('session.shopOwner.label')));
    const status = h('p', { class: 'session-auth-status', role: 'status', 'aria-live': 'polite' });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary btn--block' });
    const switchBtn = opts.accounts ? h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': function () {
      mode = mode === 'login' ? 'signup' : 'login';
      render();
    } }) : null;
    const form = h('form', { class: 'session-auth-form', novalidate: true },
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.username')), username),
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.password')), password),
      nameField, shopField,
      status, submit, switchBtn);

    function render() {
      const signup = mode === 'signup';
      nameField.hidden = !signup;
      shopField.hidden = !signup;
      username.placeholder = signup ? t('session.auth.usernameHint') : '';
      password.setAttribute('autocomplete', signup ? 'new-password' : 'current-password');
      submit.textContent = t(signup ? 'session.auth.signUp' : 'session.auth.signIn');
      if (switchBtn) switchBtn.textContent = t(signup ? 'session.auth.haveAccount' : 'session.auth.noAccount');
      showStatus('');
    }

    function showStatus(text, kind) {
      status.textContent = text;
      status.className = 'session-auth-status' + (kind ? ' is-' + kind : '');
    }

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      const signup = mode === 'signup';
      const un = username.value.trim();
      const pw = password.value; // any password, also empty; never trimmed
      if (!un) return showStatus(t('session.auth.usernameRequired'), 'error');
      submit.disabled = true;
      showStatus(t('core.loading'));
      const done = signup ? actions.signup(un, pw, name.value.trim(), shopOwner.checked) : actions.login(un, pw);
      done.then(function () {
        password.value = '';
        onDone();
      }).catch(function (err) {
        submit.disabled = false;
        showStatus(errorText(err), 'error');
      });
    });
    render();
    return form;
  }

  /** 4xx details are written for people (wrong password, username taken, …). */
  function errorText(err) {
    const detail = err && err.status >= 400 && err.status < 500 && (err.detail || err.message);
    return detail || t('session.auth.failed');
  }

  /**
   * Demo mode only: a small "Admin sign-in" button that opens a picker of the demo accounts
   * (GET /auth/demo-accounts, fetched when it opens); picking one signs in with
   * /auth/demo-login. Returns the element: wall.js places it in a corner.
   */
  function adminSignIn(onDone) {
    let open = false;
    let seq = 0; // a list that arrives after the picker closed is dropped
    const list = h('div', { class: 'session-admin-list' });
    const picker = h('div', { class: 'session-admin-picker card', id: 'session-admin-picker', role: 'dialog',
      'aria-label': t('session.admin.title'), hidden: true },
      h('div', { class: 'session-admin-head' },
        h('h2', { class: 'session-admin-title' }, t('session.admin.title')),
        h('button', { type: 'button', class: 'icon-btn', 'aria-label': t('core.close'), title: t('core.close'),
          'on:click': function () { setOpen(false); } }, '✕')),
      list);
    const button = h('button', { type: 'button', class: 'btn btn--ghost btn--sm session-admin-btn',
      'aria-expanded': 'false', 'aria-controls': 'session-admin-picker',
      'on:click': function () { setOpen(!open); } }, t('session.admin.button'));
    const host = h('div', { class: 'session-admin' }, picker, button);

    function setOpen(value) {
      open = value;
      seq++;
      picker.hidden = !open;
      button.setAttribute('aria-expanded', open ? 'true' : 'false');
      if (open) load(seq);
    }

    function load(mySeq) {
      ctx.dom.clear(list);
      list.appendChild(h('p', { class: 'muted' }, t('core.loading')));
      ctx.api.get('/auth/demo-accounts').then(function (res) {
        if (mySeq !== seq) return;
        renderList(res.accounts || []);
      }).catch(function (err) {
        if (mySeq !== seq) return;
        ctx.dom.clear(list);
        list.appendChild(h('p', { class: 'session-auth-status is-error' }, errorText(err)));
      });
    }

    function renderList(accounts) {
      ctx.dom.clear(list);
      [
        { key: 'session.account.members', items: accounts.filter(function (a) { return a.account_type !== 'merchant'; }) },
        { key: 'session.account.merchants', items: accounts.filter(function (a) { return a.account_type === 'merchant'; }) },
      ].forEach(function (g) {
        if (!g.items.length) return;
        list.appendChild(h('h3', { class: 'session-group-title' }, t(g.key)));
        list.appendChild(h('ul', { class: 'session-account-list' }, g.items.map(function (u) {
          return h('li', null, h('button', {
            type: 'button',
            class: 'session-account-row',
            'on:click': function (e) { pick(u, e.currentTarget); },
          }, ctx.ui.avatar(u, 28), h('span', { class: 'session-account-name' }, u.display_name)));
        })));
      });
    }

    function pick(user, btn) {
      btn.disabled = true;
      actions.switchAccount(user.id).then(function () {
        setOpen(false);
        onDone();
      }).catch(function (err) {
        btn.disabled = false;
        ctx.ui.toastError(err);
      });
    }

    return host;
  }

  function languageSection() {
    const current = getLang();
    return h('section', { class: 'session-section' },
      h('h3', { class: 'section-title' }, t('session.lang.title')),
      h('div', { class: 'segmented', role: 'group', 'aria-label': t('session.lang.title') }, LANG_OPTIONS.map(function (opt) {
        const active = opt.id === current;
        const translated = t('session.lang.name.' + opt.id);
        const native = nativeLanguageName(opt.script);
        return h('button', {
          type: 'button',
          class: 'segmented-btn' + (active ? ' is-active' : ''),
          'aria-pressed': active ? 'true' : 'false',
          lang: native ? opt.id : null,
          title: active ? translated : t('session.lang.switchTo', { name: translated }),
          'on:click': function () { setLang(opt.id); },
        }, native || translated);
      }))
    );
  }

  return { authForm: authForm, adminSignIn: adminSignIn, languageSection: languageSection };
}
