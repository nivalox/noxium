'use strict';

const ext = globalThis.chrome || globalThis.browser;
const SPEECH_RULESET_ID = 'speech_redirects';

let ARCHIVE_DATA = { meta: {}, botGroups: [] };
let SETTINGS = {
  enabled: true,
  includeProfileOnly: true,
};
let AVATAR_CACHE = {};

async function syncSpeechRuleset(isEnabled) {
  if (!ext.declarativeNetRequest || !ext.declarativeNetRequest.updateEnabledRulesets) return;
  try {
    await ext.declarativeNetRequest.updateEnabledRulesets(
      isEnabled
        ? { enableRulesetIds: [SPEECH_RULESET_ID], disableRulesetIds: [] }
        : { enableRulesetIds: [], disableRulesetIds: [SPEECH_RULESET_ID] }
    );
  } catch (err) {
    console.warn('[Noxium] Failed updating speech ruleset:', err);
  }
}

const INIT_PROMISE = (async () => {
  try {
    const resp = await fetch(ext.runtime.getURL('data/archived_bots.json'));
    ARCHIVE_DATA = await resp.json();
  } catch (err) {
    console.error('[Noxium] Failed to load data/archived_bots.json:', err);
  }

  try {
    const stored = await ext.storage.local.get(['enabled', 'includeProfileOnly', 'avatarCache']);
    if (typeof stored.enabled === 'boolean') SETTINGS.enabled = stored.enabled;
    if (typeof stored.includeProfileOnly === 'boolean') {
      SETTINGS.includeProfileOnly = stored.includeProfileOnly;
    }
    if (stored.avatarCache && typeof stored.avatarCache === 'object') {
      AVATAR_CACHE = stored.avatarCache;
    }
  } catch (err) {
    console.warn('[Noxium] Failed reading storage:', err);
  }

  await syncSpeechRuleset(SETTINGS.enabled);
  hydrateMissingAvatars().catch(() => {});
})();

async function hydrateMissingAvatars() {
  const targets = [];
  for (const g of ARCHIVE_DATA.botGroups || []) {
    for (const b of g.botPersonalities || []) {
      const key = (b.username || '').toLowerCase();
      if (
        Array.isArray(b._avatarProfiles) &&
        b._avatarProfiles.length > 0 &&
        !AVATAR_CACHE[key] &&
        (!b.imageUrl || b.imageUrl.includes('noavatar'))
      ) {
        targets.push({ key, candidates: b._avatarProfiles });
      }
    }
  }
  if (targets.length === 0) return;

  let changed = false;
  for (const t of targets) {
    for (const cand of t.candidates) {
      try {
        const resp = await fetch(
          `https://api.chess.com/pub/player/${encodeURIComponent(cand.toLowerCase())}`
        );
        if (resp.ok) {
          const p = await resp.json();
          if (p && p.avatar) {
            AVATAR_CACHE[t.key] = p.avatar;
            changed = true;
            break;
          }
        }
      } catch (_) {}
      await new Promise((r) => setTimeout(r, 250));
    }
  }

  if (changed) {
    await ext.storage.local.set({ avatarCache: AVATAR_CACHE }).catch(() => {});
  }
}

async function appendIntercept(info) {
  try {
    const stored = await ext.storage.local.get(['lastIntercepts']);
    const list = Array.isArray(stored.lastIntercepts) ? stored.lastIntercepts : [];
    list.unshift(Object.assign({ time: new Date().toLocaleTimeString() }, info));
    if (list.length > 15) list.length = 15;
    await ext.storage.local.set({ lastIntercepts: list });
  } catch (_) {}
}

ext.storage.onChanged.addListener((changes, area) => {
  if (area !== 'local') return;
  if (changes.enabled) {
    SETTINGS.enabled = Boolean(changes.enabled.newValue);
    syncSpeechRuleset(SETTINGS.enabled);
  }
  if (changes.includeProfileOnly) {
    SETTINGS.includeProfileOnly = Boolean(changes.includeProfileOnly.newValue);
  }
});

ext.runtime.onInstalled.addListener(() => {
  INIT_PROMISE.then(() => syncSpeechRuleset(SETTINGS.enabled));
});

ext.runtime.onStartup.addListener(() => {
  INIT_PROMISE.then(() => syncSpeechRuleset(SETTINGS.enabled));
});

ext.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || !msg.type) return;

  if (msg.type === 'GET_STATUS') {
    INIT_PROMISE.then(async () => {
      const stored = await ext.storage.local
        .get(['enabled', 'includeProfileOnly', 'lastIntercepts'])
        .catch(() => ({}));
      const settings = {
        enabled: typeof stored.enabled === 'boolean' ? stored.enabled : SETTINGS.enabled,
        includeProfileOnly:
          typeof stored.includeProfileOnly === 'boolean'
            ? stored.includeProfileOnly
            : SETTINGS.includeProfileOnly,
      };
      sendResponse({
        settings,
        meta: ARCHIVE_DATA.meta || {},
        lastIntercepts: Array.isArray(stored.lastIntercepts) ? stored.lastIntercepts : [],
      });
    });
    return true;
  }

  if (msg.type === 'RECORD_INTERCEPT' && msg.info) {
    appendIntercept(msg.info).then(() => sendResponse({ ok: true }));
    return true;
  }
});
