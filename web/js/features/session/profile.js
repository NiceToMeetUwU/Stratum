// features/session/profile.js — the signed-in parts of the account panel:
// edit your profile (name, emoji, colour), your bio and your home area (where you
// count as a local, ARCHITECTURE §1), each with its own ✏️, the "I'm a shop owner"
// switch (members only: it decides whether the account panel offers shop sign-up),
// and manage friends (search, requests, remove).
//
// API: PATCH /me, GET /users/search, GET|POST /me/friend-requests,
//      POST /me/friend-requests/{id}/accept, DELETE /me/friend-requests/{id},
//      DELETE /me/friends/{id} (docs/API.md "users").
// Events: emits data:changed {kind:'profile'} after a profile change (the role chip
//         refetches /me/context) and {kind:'friends'} after a friendship change
//         (capsules and footprints reload what friends can see).

const AVATARS = ['🙂', '🐰', '🐱', '🦊', '🐼', '🐧', '🌸', '🌻', '🍀', '🌊', '⛰️', '🍙', '☕', '🎸', '📚', '🛹'];
const COLORS = ['#2563eb', '#db2777', '#059669', '#d97706', '#7c3aed', '#0891b2', '#dc2626', '#4d7c0f'];
const SEARCH_DELAY_MS = 250;

export function createProfileUI(ctx) {
  const h = ctx.dom.h;
  const t = ctx.t;

  function saveProfile(changes) {
    return ctx.api.patch('/me', changes).then(function (me) {
      const current = ctx.store.get().me;
      if (!current || current.id !== me.id) return me; // another account signed in meanwhile
      ctx.store.set({ me: me });
      ctx.events.emit('data:changed', { kind: 'profile' });
      return me;
    });
  }

  /** The small ✏️ button next to a profile value (home area, bio). */
  function editButton(label, onClick, expandable) {
    return h('button', {
      type: 'button', class: 'icon-btn session-edit-btn', 'aria-label': label, title: label,
      'aria-expanded': expandable ? 'false' : null, 'on:click': onClick,
    }, '✏️');
  }

  // ---- profile -------------------------------------------------------------------
  /** "Edit profile" button that opens the form in place; onDone re-renders the panel. */
  function profileSection(onDone) {
    const host = h('section', { class: 'session-section session-profile' });
    const openBtn = h('button', { type: 'button', class: 'btn btn--sm', 'on:click': function () {
      ctx.dom.clear(host);
      host.appendChild(profileForm(onDone));
    } }, t('session.profile.edit'));
    host.appendChild(h('div', { class: 'session-auth-actions' }, openBtn));
    host.appendChild(homeControls(onDone));
    const shop = shopOwnerSwitch(onDone);
    if (shop) host.appendChild(shop);
    return host;
  }

  /** "I'm a shop owner" (PATCH /me is_shop_owner). Members only: a merchant already is a
   * shop. Switching it re-renders the panel, which then shows or hides shop sign-up. */
  function shopOwnerSwitch(onDone) {
    const me = ctx.store.get().me;
    if (!me || me.account_type === 'merchant') return null;
    const input = h('input', { type: 'checkbox', class: 'switch-input', checked: !!me.is_shop_owner });
    input.addEventListener('change', function () {
      const wanted = input.checked;
      input.disabled = true;
      saveProfile({ is_shop_owner: wanted }).then(function () {
        onDone();
      }).catch(function (err) {
        input.disabled = false;
        input.checked = !wanted;
        ctx.ui.toastError(err);
      });
    });
    return h('div', { class: 'session-shop-owner' },
      h('label', { class: 'switch' }, input, h('span', { class: 'switch-track' }),
        h('span', { class: 'switch-label' }, t('session.shopOwner.label'))),
      h('p', { class: 'session-note' }, t('session.shopOwner.help')));
  }

  function profileForm(onDone) {
    const me = ctx.store.get().me;
    let avatar = me.avatar;
    let color = me.color;
    const name = h('input', { type: 'text', class: 'input', maxlength: 40, required: true, value: me.display_name });
    const avatarRow = h('div', { class: 'session-picker', role: 'radiogroup', 'aria-label': t('session.profile.avatar') });
    const colorRow = h('div', { class: 'session-picker', role: 'radiogroup', 'aria-label': t('session.profile.color') });

    function renderPickers() {
      ctx.dom.clear(avatarRow);
      ctx.dom.clear(colorRow);
      AVATARS.concat(AVATARS.indexOf(avatar) < 0 ? [avatar] : []).forEach(function (a) {
        avatarRow.appendChild(h('button', {
          type: 'button', role: 'radio', class: 'session-pick' + (a === avatar ? ' is-active' : ''),
          'aria-checked': a === avatar ? 'true' : 'false',
          'on:click': function () { avatar = a; renderPickers(); },
        }, a));
      });
      COLORS.concat(COLORS.indexOf(color) < 0 ? [color] : []).forEach(function (c) {
        colorRow.appendChild(h('button', {
          type: 'button', role: 'radio', class: 'session-pick session-swatch' + (c === color ? ' is-active' : ''),
          'aria-checked': c === color ? 'true' : 'false', 'aria-label': c, style: { background: c },
          'on:click': function () { color = c; renderPickers(); },
        }));
      });
    }
    renderPickers();

    const save = h('button', { type: 'submit', class: 'btn btn--primary btn--sm' }, t('core.save'));
    const form = h('form', { class: 'session-profile-form', 'on:submit': function (e) {
      e.preventDefault();
      if (!name.value.trim()) { name.focus(); return; }
      save.disabled = true;
      saveProfile({ display_name: name.value.trim(), avatar: avatar, color: color })
        .then(function () {
          ctx.ui.toast(t('session.profile.saved'), { type: 'success' });
          onDone();
        })
        .catch(function (err) { save.disabled = false; ctx.ui.toastError(err); });
    } },
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('session.auth.name')), name),
      h('div', { class: 'field' }, h('span', { class: 'field-label' }, t('session.profile.avatar')), avatarRow),
      h('div', { class: 'field' }, h('span', { class: 'field-label' }, t('session.profile.color')), colorRow),
      h('div', { class: 'session-auth-actions' },
        save,
        h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': onDone }, t('core.cancel'))));
    return form;
  }

  /** Home area: where you are a local. Use the real device location, pick a spot, or clear. */
  function homeControls(onDone) {
    const me = ctx.store.get().me;
    const busy = { on: false };
    function setHome(home) {
      if (busy.on) return;
      busy.on = true;
      saveProfile({ home: home }).then(function (updated) {
        ctx.ui.toast(updated.home_label
          ? t('session.home.saved', { label: updated.home_label })
          : t('session.home.cleared'), { type: 'success' });
        onDone();
      }).catch(function (err) { busy.on = false; ctx.ui.toastError(err); });
    }
    function useRealLocation(btn) {
      if (!navigator.geolocation) {
        ctx.ui.toast(t('session.sim.gpsUnsupported'), { type: 'warning' });
        return;
      }
      const forId = me.id; // a fix that arrives after an account switch must not set the new account's home
      btn.disabled = true;
      btn.textContent = t('session.home.locating');
      function reset() {
        btn.disabled = false;
        btn.textContent = t('session.home.useGps');
      }
      navigator.geolocation.getCurrentPosition(
        function (pos) {
          reset();
          const now = ctx.store.get().me;
          if (!now || now.id !== forId) return;
          setHome({ lat: pos.coords.latitude, lng: pos.coords.longitude });
        },
        function (err) {
          reset();
          ctx.ui.toast(t('session.sim.gpsFailed', { msg: err.message }), { type: 'error' });
        },
        { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 }
      );
    }
    const buttons = h('div', { class: 'session-auth-actions', hidden: true },
      // The real device location, never store.position: that is the simulator's spot,
      // which for a new account is the default (Shimokitazawa) until they move.
      h('button', { type: 'button', class: 'btn btn--sm', 'on:click': function (e) { useRealLocation(e.currentTarget); } }, t('session.home.useGps')),
      h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': function () {
        ctx.map.startPick(t('session.home.pickPrompt')).then(function (picked) {
          if (picked) setHome({ lat: picked.lat, lng: picked.lng });
        });
      } }, t('session.home.pick')),
      me.home_label ? h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': function () {
        ctx.ui.confirm(t('session.home.clearConfirm'), { okLabel: t('session.home.clear'), danger: true })
          .then(function (ok) { if (ok) setHome(null); });
      } }, t('session.home.clear')) : null);
    function showOptions(e) {
      buttons.hidden = !buttons.hidden;
      e.currentTarget.setAttribute('aria-expanded', buttons.hidden ? 'false' : 'true');
    }
    // Home set: just its name and a small edit icon. Not set: one "Set home area" button.
    const line = me.home_label
      ? h('div', { class: 'session-edit-line' },
        h('span', { class: 'session-home-label' }, '🏠 ' + me.home_label),
        editButton(t('session.home.edit'), showOptions, true))
      : h('div', { class: 'session-edit-line' },
        h('button', { type: 'button', class: 'btn btn--sm', 'aria-expanded': 'false', 'on:click': showOptions }, '🏠 ' + t('session.home.set')));
    return h('div', { class: 'session-home' }, line, buttons);
  }

  /** Your bio with a small edit icon (or "Add a bio"), edited in place; onDone re-renders. */
  function bioControls(onDone) {
    const me = ctx.store.get().me;
    const host = h('div', { class: 'session-bio' });

    function showView() {
      ctx.dom.clear(host);
      host.appendChild(me.bio
        ? h('div', { class: 'session-edit-line session-bio-line' },
          h('p', { class: 'session-me-bio' }, me.bio),
          editButton(t('session.bio.edit'), showForm))
        : h('button', { type: 'button', class: 'btn btn--ghost btn--sm session-bio-add', 'on:click': showForm },
          '✏️ ' + t('session.bio.add')));
    }

    function showForm() {
      const input = h('textarea', {
        class: 'input', maxlength: 200, rows: 3,
        placeholder: t('session.profile.bioPlaceholder'), 'aria-label': t('session.profile.bio'),
      });
      input.value = me.bio || '';
      const save = h('button', { type: 'submit', class: 'btn btn--primary btn--sm' }, t('core.save'));
      ctx.dom.clear(host);
      host.appendChild(h('form', { class: 'session-bio-form', 'on:submit': function (e) {
        e.preventDefault();
        save.disabled = true;
        saveProfile({ bio: input.value.trim() }).then(function () {
          ctx.ui.toast(t('session.profile.saved'), { type: 'success' });
          onDone();
        }).catch(function (err) { save.disabled = false; ctx.ui.toastError(err); });
      } },
        input,
        h('div', { class: 'session-auth-actions' },
          save,
          h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': showView }, t('core.cancel')))));
      input.focus();
    }

    showView();
    return host;
  }

  // ---- friends -------------------------------------------------------------------
  function friendsSection() {
    const section = h('section', { class: 'session-section session-friends' },
      h('h3', { class: 'section-title' }, t('session.friends.title')));
    const search = h('input', {
      type: 'search', class: 'input', maxlength: 40, autocomplete: 'off',
      placeholder: t('session.friends.searchPlaceholder'), 'aria-label': t('session.friends.search'),
    });
    const results = h('div', { class: 'session-friend-list', 'aria-live': 'polite' });
    const requestsHost = h('div');
    const listHost = h('div');
    section.appendChild(search);
    section.appendChild(results);
    section.appendChild(requestsHost);
    section.appendChild(listHost);

    let searchSeq = 0;
    let searchTimer = null;
    let requestsSeq = 0;

    function row(user, extra, actions) {
      return h('div', { class: 'session-friend-row' },
        ctx.ui.avatar(user, 32),
        h('span', { class: 'session-account-name' }, user.display_name),
        extra || null,
        h('span', { class: 'session-friend-actions' }, actions));
    }

    function act(button, promise) {
      button.disabled = true;
      return promise.then(function (res) {
        reloadAll();
        return res;
      }).catch(function (err) {
        button.disabled = false;
        ctx.ui.toastError(err);
      });
    }

    function smallBtn(label, cls, onClick) {
      return h('button', { type: 'button', class: 'btn btn--sm ' + (cls || ''), 'on:click': function (e) { onClick(e.currentTarget); } }, label);
    }

    // search ------------------------------------------------------------------
    function runSearch() {
      const q = search.value.trim();
      const seq = ++searchSeq;
      if (q.length < 2) { ctx.dom.clear(results); return; }
      ctx.api.get('/users/search', { q: q }).then(function (res) {
        if (seq !== searchSeq) return; // superseded by newer typing
        ctx.dom.clear(results);
        const users = res.users || [];
        if (!users.length) results.appendChild(h('p', { class: 'muted' }, t('session.friends.noResults')));
        users.forEach(function (u) { results.appendChild(searchRow(u)); });
      }).catch(function (err) {
        if (seq === searchSeq) ctx.ui.toastError(err);
      });
    }
    function searchRow(u) {
      let action;
      if (u.friendship === 'friend') action = h('span', { class: 'chip chip--soft' }, t('session.account.friendTag'));
      else if (u.friendship === 'outgoing') action = h('span', { class: 'chip' }, t('session.friends.requested'));
      else if (u.friendship === 'incoming') action = smallBtn(t('session.friends.accept'), 'btn--primary', function (b) { accept(b, u); });
      else action = smallBtn(t('session.friends.add'), 'btn--primary', function (b) {
        act(b, ctx.api.post('/me/friend-requests', { user_id: u.id })).then(function (res) {
          if (res && res.status === 'friends') announceFriend(u);
          else if (res) ctx.ui.toast(t('session.friends.sent', { name: u.display_name }), { type: 'success' });
        });
      });
      return row(u, null, action);
    }
    search.addEventListener('input', function () {
      searchSeq++; // inputs changed: a pending result for the old text must not land
      clearTimeout(searchTimer);
      searchTimer = setTimeout(runSearch, SEARCH_DELAY_MS);
    });

    function announceFriend(u) {
      ctx.ui.toast(t('session.friends.nowFriends', { name: u.display_name }), { type: 'success' });
    }

    /** Accept u's friend request. */
    function accept(button, u) {
      act(button, ctx.api.post('/me/friend-requests/' + encodeURIComponent(u.id) + '/accept', {})).then(function (res) {
        if (res) announceFriend(u);
      });
    }

    /** Decline u's request to me, or cancel mine to u (the same DELETE). */
    function dropRequest(button, u) {
      act(button, ctx.api.del('/me/friend-requests/' + encodeURIComponent(u.id)));
    }

    // requests + friends ----------------------------------------------------------
    function reloadAll() {
      const seq = ++requestsSeq;
      const meId = (ctx.store.get().me || {}).id;
      return Promise.all([ctx.api.get('/me/friend-requests'), ctx.api.get('/me/friends')]).then(function (r) {
        if (seq !== requestsSeq || (ctx.store.get().me || {}).id !== meId) return; // superseded or another account
        const before = (ctx.store.get().friends || []).map(function (f) { return f.id; }).sort().join(',');
        const friends = r[1].friends || [];
        ctx.store.set({ friends: friends });
        if (friends.map(function (f) { return f.id; }).sort().join(',') !== before) {
          ctx.events.emit('data:changed', { kind: 'friends' });
        }
        renderRequests(r[0]);
        renderFriends(friends);
        if (search.value.trim().length >= 2) runSearch();
      }).catch(function (err) {
        if (seq === requestsSeq) ctx.ui.toastError(err);
      });
    }

    function renderRequests(req) {
      ctx.dom.clear(requestsHost);
      const incoming = req.incoming || [];
      const outgoing = req.outgoing || [];
      if (incoming.length) {
        requestsHost.appendChild(h('h4', { class: 'session-subtitle' }, t('session.friends.incoming', { n: incoming.length })));
        incoming.forEach(function (r) {
          requestsHost.appendChild(row(r.user, null, [
            smallBtn(t('session.friends.accept'), 'btn--primary', function (b) { accept(b, r.user); }),
            smallBtn(t('session.friends.decline'), 'btn--ghost', function (b) { dropRequest(b, r.user); }),
          ]));
        });
      }
      if (outgoing.length) {
        requestsHost.appendChild(h('h4', { class: 'session-subtitle' }, t('session.friends.outgoing', { n: outgoing.length })));
        outgoing.forEach(function (r) {
          requestsHost.appendChild(row(r.user, h('span', { class: 'chip' }, t('session.friends.requested')),
            smallBtn(t('session.friends.cancel'), 'btn--ghost', function (b) { dropRequest(b, r.user); })));
        });
      }
    }

    function renderFriends(friends) {
      ctx.dom.clear(listHost);
      listHost.appendChild(h('h4', { class: 'session-subtitle' }, t('session.friends.list', { n: friends.length })));
      if (!friends.length) {
        listHost.appendChild(h('p', { class: 'session-note' }, t('session.friends.empty')));
        return;
      }
      friends.forEach(function (f) {
        listHost.appendChild(row(f, null, smallBtn(t('session.friends.remove'), 'btn--ghost', function (b) {
          ctx.ui.confirm(t('session.friends.removeConfirm', { name: f.display_name }),
            { okLabel: t('session.friends.remove'), danger: true }).then(function (ok) {
            if (ok) act(b, ctx.api.del('/me/friends/' + encodeURIComponent(f.id)));
          });
        })));
      });
    }

    requestsHost.appendChild(h('p', { class: 'muted' }, t('core.loading')));
    reloadAll();
    return section;
  }

  return { profileSection: profileSection, bioControls: bioControls, friendsSection: friendsSection };
}
