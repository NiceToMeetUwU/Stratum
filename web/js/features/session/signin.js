// features/session/signin.js — the sign-in pieces shared by the sign-in wall (wall.js)
// and the account panel (account.js): the email sign-in / sign-up form, the demo
// account list (demo mode only) and the language switch. Both call onDone() after an attempt; the caller
// decides what to show next.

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

/** actions: {login(email, pw), signup(email, pw, name), switchAccount(userId)} → {authForm, demoSection, languageSection} */
export function createSignIn(ctx, actions) {
  const h = ctx.dom.h;
  const t = ctx.t;

  function demoSection(onDone) {
    const listHost = h('div', { class: 'session-accounts' }, h('p', { class: 'muted' }, t('core.loading')));
    loadAccounts().then(function (accounts) {
      renderAccountList(listHost, accounts, onDone);
    }).catch(function (err) {
      ctx.dom.clear(listHost);
      listHost.appendChild(h('p', { class: 'muted' }, t('session.account.loadFailed')));
      console.error(err);
    });
    return h('section', { class: 'session-section' },
      h('h3', { class: 'section-title' }, t('session.account.switchTitle')),
      h('p', { class: 'session-note' }, t('session.account.demoNote')),
      listHost);
  }

  function authForm(onDone, initialMode) {
    let mode = initialMode; // 'login' | 'signup'
    const name = h('input', { type: 'text', class: 'input', maxlength: 40, autocomplete: 'nickname', placeholder: t('session.auth.namePlaceholder') });
    const email = h('input', { type: 'email', class: 'input', maxlength: 254, autocomplete: 'email', required: true, placeholder: 'you@example.com' });
    const password = h('input', { type: 'password', class: 'input', maxlength: 72, required: true });
    const nameField = h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.name')), name);
    const status = h('p', { class: 'session-auth-status', role: 'status', 'aria-live': 'polite' });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary btn--block' });
    const switchBtn = h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': function () {
      mode = mode === 'login' ? 'signup' : 'login';
      render();
    } });
    const form = h('form', { class: 'session-auth-form', novalidate: true },
      nameField,
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.email')), email),
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.password')), password),
      status, submit, switchBtn);

    function render() {
      const signup = mode === 'signup';
      nameField.hidden = !signup;
      password.setAttribute('autocomplete', signup ? 'new-password' : 'current-password');
      password.placeholder = signup ? t('session.auth.passwordHint') : '';
      submit.textContent = t(signup ? 'session.auth.signUp' : 'session.auth.signIn');
      switchBtn.textContent = t(signup ? 'session.auth.haveAccount' : 'session.auth.noAccount');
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
      if (!em || !pw || (signup && !nm)) return showStatus(t('session.auth.required'), 'error');
      if (signup && pw.length < 8) return showStatus(t('session.auth.passwordHint'), 'error');
      submit.disabled = true;
      showStatus(t('core.loading'));
      const done = signup ? actions.signup(em, pw, nm) : actions.login(em, pw);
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

  function renderAccountList(listHost, accounts, onDone) {
    ctx.dom.clear(listHost);
    const groups = [
      { key: 'session.account.members', items: accounts.filter(function (a) { return a.account_type !== 'merchant'; }) },
      { key: 'session.account.merchants', items: accounts.filter(function (a) { return a.account_type === 'merchant'; }) },
    ];
    groups.forEach(function (g) {
      if (!g.items.length) return;
      listHost.appendChild(h('h4', { class: 'session-group-title' }, t(g.key)));
      listHost.appendChild(h('ul', { class: 'session-account-list' }, g.items.map(function (u) {
        return h('li', null, accountRow(u, listHost, onDone));
      })));
    });
  }

  function accountRow(user, listHost, onDone) {
    const s = ctx.store.get();
    const isCurrent = !!(s.me && s.me.id === user.id);
    const isFriend = (s.friends || []).some(function (f) { return f.id === user.id; });
    return h('button', {
      type: 'button',
      class: 'session-account-row' + (isCurrent ? ' is-current' : ''),
      'aria-current': isCurrent ? 'true' : null,
      disabled: isCurrent,
      'on:click': function () { onSwitch(user, listHost, onDone); },
    },
      ctx.ui.avatar(user, 36),
      h('span', { class: 'session-account-name' }, user.display_name),
      isFriend ? h('span', { class: 'chip chip--soft' }, t('session.account.friendTag')) : null,
      isCurrent ? h('span', { class: 'chip chip--accent' }, t('session.account.currentTag')) : null
    );
  }

  function onSwitch(user, listHost, onDone) {
    ctx.dom.qsa('button', listHost).forEach(function (b) { b.disabled = true; });
    listHost.classList.add('is-busy');
    actions.switchAccount(user.id).then(onDone, function (err) {
      ctx.ui.toastError(err);
      // Usable again (the wall stays and does not re-render; the panel re-renders anyway).
      ctx.dom.qsa('button', listHost).forEach(function (b) { b.disabled = b.classList.contains('is-current'); });
      listHost.classList.remove('is-busy');
      onDone();
    });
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

  return { authForm: authForm, demoSection: demoSection, languageSection: languageSection };
}
