// features/session/account.js — avatar button in the top bar and the account
// panel: current user card, profile + home area + bio + friends (profile.js), the
// entries other features add with ui.addAccountItem (e.g. "My footprints", "For shop
// owners"), sign out, email sign-in / sign-up, demo account switcher (demo mode only),
// language toggle.

import { setLang, getLang } from '../../core/i18n.js';
import { createProfileUI } from './profile.js';

const PANEL_ID = 'session-account';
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

export function createAccountUI(ctx, actions) {
  const h = ctx.dom.h;
  const t = ctx.t;

  const profile = createProfileUI(ctx);

  const button = h('button', {
    type: 'button',
    class: 'account-btn',
    'aria-haspopup': 'dialog',
    'aria-label': t('session.account.open'),
    'on:click': togglePanel,
  });
  const slot = ctx.dom.qs('#account-slot');
  if (slot) slot.appendChild(button);

  function renderButton() {
    ctx.dom.clear(button);
    button.appendChild(ctx.ui.avatar(ctx.store.get().me, 36));
  }

  function togglePanel() {
    if (ctx.ui.currentPanel() === PANEL_ID) ctx.ui.closePanel(PANEL_ID);
    else openPanel();
  }

  function openPanel() {
    const content = h('div', { class: 'session-account' });
    ctx.ui.openPanel({ id: PANEL_ID, title: t('session.account.title'), content: content });
    renderPanel(content);
  }

  function renderPanel(content) {
    function rerender() {
      if (ctx.ui.currentPanel() === PANEL_ID) renderPanel(content);
    }
    ctx.dom.clear(content);
    content.appendChild(currentUserCard(rerender));
    if (ctx.store.get().me) {
      content.appendChild(profile.profileSection(rerender));
      entrySections().forEach(function (section) { content.appendChild(section); });
      content.appendChild(profile.friendsSection());
    }
    const authHost = h('div');
    const demoHost = h('div');
    content.appendChild(authHost);
    content.appendChild(demoHost);
    content.appendChild(languageSection());
    actions.authConfig().then(function (cfg) {
      if (cfg.accounts) authHost.appendChild(authSection(content));
      if (cfg.demo_login) demoHost.appendChild(demoSection(content));
    });
  }

  /** One section per group of the entries features registered (ui.addAccountItem). */
  function entrySections() {
    const groups = [];
    ctx.ui.accountItems(ctx.store.get()).forEach(function (item) {
      let group = groups.filter(function (g) { return g.title === item.group; })[0];
      if (!group) {
        group = { title: item.group, items: [] };
        groups.push(group);
      }
      group.items.push(item);
    });
    return groups.map(function (group) {
      return h('section', { class: 'session-section' },
        group.title ? h('h3', { class: 'section-title' }, group.title) : null,
        h('ul', { class: 'session-account-list' }, group.items.map(function (item) {
          return h('li', null, h('button', {
            type: 'button',
            class: 'session-account-row',
            'on:click': function () {
              ctx.ui.closePanel(PANEL_ID);
              item.onClick();
            },
          },
            h('span', { class: 'session-entry-icon', 'aria-hidden': 'true' }, item.icon),
            h('span', { class: 'session-account-name' }, item.label)));
        })));
    });
  }

  function demoSection(content) {
    const listHost = h('div', { class: 'session-accounts' }, h('p', { class: 'muted' }, t('core.loading')));
    loadAccounts().then(function (accounts) {
      renderAccountList(listHost, accounts, content);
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

  /**
   * Email sign-in / sign-up. Signed out: the form is open. Signed in: a sign-out
   * button, and the form behind "use another account".
   */
  function authSection(content) {
    const me = ctx.store.get().me;
    const section = h('section', { class: 'session-section session-auth' },
      h('h3', { class: 'section-title' }, t('session.auth.title')));
    const formHost = h('div');
    if (me) {
      section.appendChild(h('div', { class: 'session-auth-actions' },
        h('button', { type: 'button', class: 'btn btn--sm', 'on:click': function (e) {
          e.target.disabled = true;
          actions.logout().then(function () { if (ctx.ui.currentPanel() === PANEL_ID) renderPanel(content); });
        } }, t('session.auth.signOut')),
        h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': function (e) {
          e.target.hidden = true;
          formHost.appendChild(authForm(content, 'login'));
        } }, t('session.auth.otherAccount'))));
    } else {
      formHost.appendChild(authForm(content, 'login'));
    }
    section.appendChild(formHost);
    return section;
  }

  function authForm(content, initialMode) {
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
        if (ctx.ui.currentPanel() === PANEL_ID) renderPanel(content);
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

  /** Avatar, name, account type and bio (edited in place); onDone re-renders the panel. */
  function currentUserCard(onDone) {
    const me = ctx.store.get().me;
    if (!me) return h('div', { class: 'card session-me' }, h('p', { class: 'muted' }, t('session.account.notSignedIn')));
    const typeEl = me.account_type === 'merchant'
      ? ctx.ui.roleBadge('merchant')
      : h('span', { class: 'chip' }, t('session.account.type.member'));
    return h('div', { class: 'card session-me', style: { '--avatar-color': me.color } },
      ctx.ui.avatar(me, 56),
      h('div', { class: 'session-me-info' },
        h('div', { class: 'session-me-name' }, me.display_name),
        h('div', { class: 'session-me-meta' }, typeEl), // home area: profile.js
        profile.bioControls(onDone)
      )
    );
  }

  function loadAccounts() {
    if (demoAccounts) return Promise.resolve(demoAccounts);
    return ctx.api.get('/auth/demo-accounts').then(function (res) {
      demoAccounts = res.accounts || [];
      return demoAccounts;
    });
  }

  function renderAccountList(listHost, accounts, content) {
    ctx.dom.clear(listHost);
    const groups = [
      { key: 'session.account.members', items: accounts.filter(function (a) { return a.account_type !== 'merchant'; }) },
      { key: 'session.account.merchants', items: accounts.filter(function (a) { return a.account_type === 'merchant'; }) },
    ];
    groups.forEach(function (g) {
      if (!g.items.length) return;
      listHost.appendChild(h('h4', { class: 'session-group-title' }, t(g.key)));
      listHost.appendChild(h('ul', { class: 'session-account-list' }, g.items.map(function (u) {
        return h('li', null, accountRow(u, listHost, content));
      })));
    });
  }

  function accountRow(user, listHost, content) {
    const s = ctx.store.get();
    const isCurrent = !!(s.me && s.me.id === user.id);
    const isFriend = (s.friends || []).some(function (f) { return f.id === user.id; });
    return h('button', {
      type: 'button',
      class: 'session-account-row' + (isCurrent ? ' is-current' : ''),
      'aria-current': isCurrent ? 'true' : null,
      disabled: isCurrent,
      'on:click': function () { onSwitch(user, listHost, content); },
    },
      ctx.ui.avatar(user, 36),
      h('span', { class: 'session-account-name' }, user.display_name),
      isFriend ? h('span', { class: 'chip chip--soft' }, t('session.account.friendTag')) : null,
      isCurrent ? h('span', { class: 'chip chip--accent' }, t('session.account.currentTag')) : null
    );
  }

  function onSwitch(user, listHost, content) {
    ctx.dom.qsa('button', listHost).forEach(function (b) { b.disabled = true; });
    listHost.classList.add('is-busy');
    actions.switchAccount(user.id).then(function () {
      if (ctx.ui.currentPanel() === PANEL_ID) renderPanel(content);
    }).catch(function (err) {
      ctx.ui.toastError(err);
      if (ctx.ui.currentPanel() === PANEL_ID) renderPanel(content);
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

  ctx.store.subscribe(function (state, changed) {
    if (changed.indexOf('me') >= 0) renderButton();
  });
  renderButton();
}
