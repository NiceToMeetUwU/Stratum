// features/session/signin.js — the sign-in pieces shared by the sign-in wall (wall.js)
// and the account panel (account.js): the sign-in / sign-up form and the language
// switch. In demo mode the form also signs in to a demo account by its name (its
// fixed seed id without the prefix: u_an → "an", u_m_kamo → "kamo") with an empty
// password, and lists those names. Callers get onDone() after an attempt.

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

let demoAccounts = null; // cached /auth/demo-accounts result

/** A demo account's sign-in name: its seed id without "u_" / "u_m_" (u_an → "an"). */
function demoName(user) {
  return user.id.replace(/^u_(m_)?/, '');
}

/** actions: {login(email, pw), signup(email, pw, name), switchAccount(userId)} → {authForm, languageSection} */
export function createSignIn(ctx, actions) {
  const h = ctx.dom.h;
  const t = ctx.t;

  /** opts: {accounts, demo} from /auth/config: email accounts exist / demo names work. */
  function authForm(onDone, initialMode, opts) {
    const demo = !!opts.demo;
    let mode = opts.accounts ? initialMode : 'login'; // 'login' | 'signup'
    const name = h('input', { type: 'text', class: 'input', maxlength: 40, autocomplete: 'nickname', placeholder: t('session.auth.namePlaceholder') });
    const email = h('input', { type: demo ? 'text' : 'email', class: 'input', maxlength: 254, autocomplete: demo ? 'username' : 'email',
      autocapitalize: 'none', spellcheck: 'false', required: true, placeholder: demo ? t('session.auth.demoPlaceholder') : 'you@example.com' });
    const password = h('input', { type: 'password', class: 'input', maxlength: 72 });
    const nameField = h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.name')), name);
    const status = h('p', { class: 'session-auth-status', role: 'status', 'aria-live': 'polite' });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary btn--block' });
    const switchBtn = opts.accounts ? h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': function () {
      mode = mode === 'login' ? 'signup' : 'login';
      render();
    } }) : null;
    const hint = demo ? demoHint(email, password) : null;
    const form = h('form', { class: 'session-auth-form', novalidate: true },
      nameField,
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t(demo ? 'session.auth.emailOrDemo' : 'session.auth.email')), email),
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.password')), password),
      status, submit, switchBtn, hint);

    function render() {
      const signup = mode === 'signup';
      nameField.hidden = !signup;
      password.setAttribute('autocomplete', signup ? 'new-password' : 'current-password');
      password.placeholder = signup ? t('session.auth.passwordHint') : '';
      submit.textContent = t(signup ? 'session.auth.signUp' : 'session.auth.signIn');
      if (switchBtn) switchBtn.textContent = t(signup ? 'session.auth.haveAccount' : 'session.auth.noAccount');
      if (hint) hint.hidden = signup;
      status.textContent = '';
      status.className = 'session-auth-status';
    }

    function showStatus(text, kind) {
      status.textContent = text;
      status.className = 'session-auth-status' + (kind ? ' is-' + kind : '');
    }

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      const signup = mode === 'signup';
      const em = email.value.trim();
      const pw = password.value;
      const nm = name.value.trim();
      const asDemo = demo && !signup && em && em.indexOf('@') < 0;
      if (!asDemo && (!em || !pw || (signup && !nm))) return showStatus(t('session.auth.required'), 'error');
      if (signup && pw.length < 8) return showStatus(t('session.auth.passwordHint'), 'error');
      submit.disabled = true;
      showStatus(t('core.loading'));
      const done = asDemo ? demoLogin(em) : signup ? actions.signup(em, pw, nm) : actions.login(em, pw);
      done.then(function (result) {
        password.value = '';
        if (result === 'confirm_email') {
          submit.disabled = false;
          showStatus(t('session.auth.checkEmail', { email: em }), 'success');
          return;
        }
        onDone();
      }).catch(function (err) {
        submit.disabled = false;
        // 4xx details are written for people (wrong password, rate limit, …).
        const detail = err && err.status >= 400 && err.status < 500 && (err.detail || err.message);
        showStatus(detail || t('session.auth.failed'), 'error');
      });
    });
    render();
    return form;
  }

  function loadAccounts() {
    if (demoAccounts) return Promise.resolve(demoAccounts);
    return ctx.api.get('/auth/demo-accounts').then(function (res) {
      demoAccounts = res.accounts || [];
      return demoAccounts;
    });
  }

  /** Sign in to the demo account with this name; rejects with a readable message if none. */
  function demoLogin(nameText) {
    const wanted = nameText.toLowerCase();
    return loadAccounts().then(function (accounts) {
      const user = accounts.filter(function (u) { return demoName(u) === wanted; })[0];
      if (!user) {
        const err = new Error(t('session.auth.demoUnknown', { name: nameText }));
        err.status = 404;
        throw err;
      }
      return actions.switchAccount(user.id);
    });
  }

  /** "Demo: a name below, empty password", then the names; a tap fills the field. */
  function demoHint(email, password) {
    const host = h('div', { class: 'session-demo' }, h('p', { class: 'session-note' }, t('session.auth.demoHint')));
    loadAccounts().then(function (accounts) {
      [
        { key: 'session.account.members', items: accounts.filter(function (a) { return a.account_type !== 'merchant'; }) },
        { key: 'session.account.merchants', items: accounts.filter(function (a) { return a.account_type === 'merchant'; }) },
      ].forEach(function (g) {
        if (!g.items.length) return;
        host.appendChild(h('p', { class: 'session-demo-names' },
          h('span', { class: 'session-group-title' }, t(g.key)),
          g.items.map(function (u) {
            return h('button', {
              type: 'button',
              class: 'session-demo-name',
              title: u.display_name,
              'on:click': function () {
                email.value = demoName(u);
                password.value = '';
                email.focus();
              },
            }, demoName(u));
          })));
      });
    }).catch(function (err) {
      console.error(err); // the hint still says how; typing a name still works or explains
    });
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

  return { authForm: authForm, languageSection: languageSection };
}
