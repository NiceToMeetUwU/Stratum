// features/session/signin.js — the sign-in pieces shared by the sign-in wall (wall.js)
// and the account panel (account.js): the email sign-in / sign-up form and the demo
// account list (demo mode only). Both call onDone() after an attempt; the caller
// decides what to show next.

let demoAccounts = null; // cached /auth/demo-accounts result

/** actions: {login(email, pw), signup(email, pw, name), switchAccount(userId)} → {authForm, demoSection} */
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
      onDone();
    });
  }

  return { authForm: authForm, demoSection: demoSection };
}
