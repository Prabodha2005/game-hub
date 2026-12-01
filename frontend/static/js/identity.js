/**
 * Shared Guest-friendly Player Identity & Optional Auth Helper (PlayerIdentity)
 */
(function (global) {
  'use strict';

  const GUEST_NAME_KEY = 'gamehub_player_name';
  const AUTH_TOKEN_KEY = 'gamehub_auth_token';
  const AUTH_USER_KEY = 'gamehub_auth_user';

  function getAuthSession() {
    const token = localStorage.getItem(AUTH_TOKEN_KEY);
    const username = localStorage.getItem(AUTH_USER_KEY);
    if (token && username) {
      return { token, username };
    }
    return null;
  }

  function getPlayerName() {
    const session = getAuthSession();
    if (session) return session.username;
    const saved = (localStorage.getItem(GUEST_NAME_KEY) || '').trim();
    return saved || 'Guest_01';
  }

  function applyUiState({
    inputEl,
    editIconEl,
    verifiedIconEl,
    signInBtnEl,
    signOutBtnEl,
  }) {
    const session = getAuthSession();
    if (session) {
      if (inputEl) {
        inputEl.value = session.username;
        inputEl.readOnly = true;
        inputEl.title = 'Signed in account (Sign Out to edit guest name)';
      }
      if (editIconEl) editIconEl.classList.add('hidden');
      if (verifiedIconEl) verifiedIconEl.classList.remove('hidden');
      if (signInBtnEl) signInBtnEl.classList.add('hidden');
      if (signOutBtnEl) signOutBtnEl.classList.remove('hidden');
    } else {
      if (inputEl) {
        inputEl.readOnly = false;
        inputEl.value = localStorage.getItem(GUEST_NAME_KEY) || '';
        inputEl.title = 'Click to edit your player name';
      }
      if (editIconEl) editIconEl.classList.remove('hidden');
      if (verifiedIconEl) verifiedIconEl.classList.add('hidden');
      if (signInBtnEl) signInBtnEl.classList.remove('hidden');
      if (signOutBtnEl) signOutBtnEl.classList.add('hidden');
    }
  }

  async function verifyStoredSession(uiEls, onNameChange) {
    const session = getAuthSession();
    if (!session) return;
    try {
      const res = await fetch('/api/auth/me', {
        headers: { Authorization: `Bearer ${session.token}` },
      });
      if (!res.ok) {
        localStorage.removeItem(AUTH_TOKEN_KEY);
        localStorage.removeItem(AUTH_USER_KEY);
        applyUiState(uiEls);
        if (onNameChange) onNameChange(getPlayerName());
      }
    } catch (_err) {
      // Keep cached session if offline momentarily
    }
  }

  const PlayerIdentity = {
    getPlayerName,
    getAuthSession,

    setAuthenticated(username, token) {
      localStorage.setItem(AUTH_USER_KEY, username);
      localStorage.setItem(AUTH_TOKEN_KEY, token);
    },

    signOut() {
      localStorage.removeItem(AUTH_USER_KEY);
      localStorage.removeItem(AUTH_TOKEN_KEY);
    },

    init({
      inputId = 'player-name',
      editIconId = 'player-edit-icon',
      verifiedIconId = 'player-verified-icon',
      signInBtnId = 'auth-open-btn',
      signOutBtnId = 'auth-signout-btn',
      onNameChange = null,
    } = {}) {
      const inputEl = document.getElementById(inputId);
      const editIconEl = document.getElementById(editIconId);
      const verifiedIconEl = document.getElementById(verifiedIconId);
      const signInBtnEl = document.getElementById(signInBtnId);
      const signOutBtnEl = document.getElementById(signOutBtnId);

      const uiEls = {
        inputEl,
        editIconEl,
        verifiedIconEl,
        signInBtnEl,
        signOutBtnEl,
      };

      applyUiState(uiEls);

      if (editIconEl && inputEl) {
        editIconEl.addEventListener('click', () => {
          if (!inputEl.readOnly) inputEl.focus();
        });
      }

      let debounceTimer = null;
      if (inputEl) {
        inputEl.addEventListener('input', () => {
          if (inputEl.readOnly) return;
          const cleaned = inputEl.value.trim().slice(0, 20);
          if (cleaned) {
            localStorage.setItem(GUEST_NAME_KEY, cleaned);
          } else {
            localStorage.removeItem(GUEST_NAME_KEY);
          }
          clearTimeout(debounceTimer);
          debounceTimer = setTimeout(() => {
            if (onNameChange) onNameChange(getPlayerName());
          }, 260);
        });

        inputEl.addEventListener('change', () => {
          if (inputEl.readOnly) return;
          clearTimeout(debounceTimer);
          const cleaned = inputEl.value.trim().slice(0, 20);
          if (cleaned) {
            localStorage.setItem(GUEST_NAME_KEY, cleaned);
          } else {
            localStorage.removeItem(GUEST_NAME_KEY);
          }
          if (onNameChange) onNameChange(getPlayerName());
        });
      }

      if (signOutBtnEl) {
        signOutBtnEl.addEventListener('click', () => {
          this.signOut();
          applyUiState(uiEls);
          if (onNameChange) onNameChange(getPlayerName());
        });
      }

      verifyStoredSession(uiEls, onNameChange);

      return {
        refresh() {
          applyUiState(uiEls);
          if (onNameChange) onNameChange(getPlayerName());
        },
      };
    },
  };

  global.PlayerIdentity = PlayerIdentity;
})(window);
