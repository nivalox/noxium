/* Noxium: Background Request Interceptor (Firefox) */
'use strict';

let ARCHIVE_DATA = { meta: {}, botGroups: [] };
let SETTINGS = {
  enabled: true,
  includeProfileOnly: true,
};
let LAST_INTERCEPTS = [];
// Bots that reuse another bot's voice lines: slug -> slug whose speech file is served
const SPEECH_ALIASES = {};

const LOCAL_SPEECH_FILES = {
  "zotez": "data/speech/Zotez.txt",
  "zombianobot": "data/speech/ZombianoBot.txt",
  "zombiachtchi": "data/speech/Zombiachtchi.txt",
  "zombaru": "data/speech/Zombaru.txt"
};

const ARCHIVE_LOAD_PROMISE = (async () => {
  try {
    const resp = await fetch(browser.runtime.getURL('data/archived_bots.json'));
    ARCHIVE_DATA = await resp.json();
    let localSpeechCount = 0;
    for (const g of ARCHIVE_DATA.botGroups || []) {
      for (const b of g.botPersonalities || []) {
        if (b && b.username && b._speechAlias) {
          SPEECH_ALIASES[b.username.toLowerCase()] = String(b._speechAlias).toLowerCase();
        }
        if (b && b.username && b._localSpeech) {
          LOCAL_SPEECH_FILES[b.username.toLowerCase()] = b._localSpeech;
          localSpeechCount++;
        }
      }
    }
    console.log(
      `[Noxium] Loaded ${ARCHIVE_DATA.botGroups.length} groups (${ARCHIVE_DATA.meta.botCount} bots, ${localSpeechCount} local speech files).`
    );
  } catch (err) {
    console.error('[Noxium] Failed to load data/archived_bots.json:', err);
  }

  try {
    const stored = await browser.storage.local.get(['enabled', 'includeProfileOnly', 'avatarCache']);
    if (typeof stored.enabled === 'boolean') SETTINGS.enabled = stored.enabled;
    if (typeof stored.includeProfileOnly === 'boolean') {
      SETTINGS.includeProfileOnly = stored.includeProfileOnly;
    }
    if (stored.avatarCache && typeof stored.avatarCache === 'object') {
      AVATAR_CACHE = stored.avatarCache;
    }
  } catch (err) {
    console.warn('[Noxium] Could not read storage settings:', err);
  }

  hydrateMissingAvatars().catch(() => {});
})();

browser.storage.onChanged.addListener((changes, area) => {
  if (area !== 'local') return;
  if (changes.enabled) SETTINGS.enabled = Boolean(changes.enabled.newValue);
  if (changes.includeProfileOnly) {
    SETTINGS.includeProfileOnly = Boolean(changes.includeProfileOnly.newValue);
  }
});

let AVATAR_CACHE = {};

function sanitizeBotForChessCom(bot) {
  const clean = Object.assign({}, bot);
  const cachedAv = AVATAR_CACHE[(clean.username || '').toLowerCase()];
  if (cachedAv && (!clean.imageUrl || clean.imageUrl.includes('noavatar'))) {
    clean.imageUrl = cachedAv;
    if (!clean.avatarWithoutBackground) clean.avatarWithoutBackground = cachedAv;
  }
  delete clean._hasSpeech;
  delete clean._archiveYear;
  delete clean._avatarProfiles;
  delete clean._localSpeech;
  delete clean._isCustom;
  delete clean._speechAlias;
  return clean;
}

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
        const resp = await fetch(`https://api.chess.com/pub/player/${encodeURIComponent(cand.toLowerCase())}`);
        if (resp.ok) {
          const p = await resp.json();
          if (p && p.avatar) {
            AVATAR_CACHE[t.key] = p.avatar;
            changed = true;
            console.log(`[Noxium] Hydrated avatar for ${t.key} from ${cand}`);
            break;
          }
        }
      } catch (_) {}
      await new Promise((r) => setTimeout(r, 250));
    }
  }

  if (changed) {
    browser.storage.local.set({ avatarCache: AVATAR_CACHE }).catch(() => {});
  }
}

function buildInjectedGroups(includePersonalities, existingNamesLower, existingUuids) {
  const out = [];
  for (const g of ARCHIVE_DATA.botGroups || []) {
    const nameKey = (g.name || '').trim().toLowerCase();
    if (existingNamesLower.has(nameKey) || existingUuids.has(g.uuid)) {
      continue;
    }

    const filteredBots = (g.botPersonalities || [])
      .filter((b) => SETTINGS.includeProfileOnly || b._hasSpeech)
      .map(sanitizeBotForChessCom);

    if (filteredBots.length === 0) continue;

    if (includePersonalities) {
      out.push({
        uuid: g.uuid,
        name: g.name,
        clubUuid: g.clubUuid || '',
        avatar: g.avatar || '',
        configurationKey: g.configurationKey || '',
        botPersonalities: filteredBots,
      });
    } else {
      out.push({
        uuid: g.uuid,
        name: g.name,
        avatar: g.avatar || '',
        configurationKey: g.configurationKey || '',
      });
    }
  }
  return out;
}

function buildInjectedPersonalitiesFlat(existingUsernamesLower, requestedGroupUuid) {
  const out = [];
  for (const g of ARCHIVE_DATA.botGroups || []) {
    if (requestedGroupUuid && g.uuid !== requestedGroupUuid) continue;
    for (const b of g.botPersonalities || []) {
      if (!SETTINGS.includeProfileOnly && !b._hasSpeech) continue;
      if (existingUsernamesLower.has((b.username || '').toLowerCase())) continue;
      const clean = sanitizeBotForChessCom(b);
      clean.groupUuid = g.uuid;
      out.push(clean);
    }
  }
  return out;
}

function recordIntercept(info) {
  LAST_INTERCEPTS.unshift(Object.assign({ time: new Date().toLocaleTimeString() }, info));
  if (LAST_INTERCEPTS.length > 15) LAST_INTERCEPTS.length = 15;
  browser.storage.local.set({ lastIntercepts: LAST_INTERCEPTS }).catch(() => {});
}

function concatChunks(chunks) {
  let total = 0;
  for (const c of chunks) total += c.byteLength;
  const merged = new Uint8Array(total);
  let offset = 0;
  for (const c of chunks) {
    merged.set(c, offset);
    offset += c.byteLength;
  }
  return merged;
}

function parseRequestBodyJson(details) {
  try {
    const raw = details.requestBody && details.requestBody.raw;
    if (!raw || !raw.length || !raw[0].bytes) return null;
    const text = new TextDecoder('utf-8').decode(new Uint8Array(raw[0].bytes));
    return JSON.parse(text);
  } catch (_) {
    return null;
  }
}

browser.webRequest.onBeforeRequest.addListener(
  (details) => {
    if (!SETTINGS.enabled) return;
    // Never touch CORS preflight OPTIONS requests
    if (details.method === 'OPTIONS') return;

    const reqBodyJson = parseRequestBodyJson(details);
    const filter = browser.webRequest.filterResponseData(details.requestId);
    const chunks = [];

    filter.ondata = (event) => {
      chunks.push(new Uint8Array(event.data));
    };

    filter.onstop = async () => {
      const rawBytes = concatChunks(chunks);
      const endpoint = details.url.split('?')[0].split('/').slice(-2).join('/');

      try {
        await ARCHIVE_LOAD_PROMISE;

        if (!SETTINGS.enabled || rawBytes.byteLength === 0) {
          filter.write(rawBytes);
          filter.close();
          return;
        }

        const text = new TextDecoder('utf-8').decode(rawBytes);
        const data = JSON.parse(text);
        let modified = false;
        let injectedCount = 0;
        let mode = 'passthrough';

        // 1. ListBotGroups (new RPC) or legacy /callback/bot-personalities
        if (data && Array.isArray(data.botGroups)) {
          const hasInlinePersonalities = data.botGroups.some(
            (g) => Array.isArray(g.botPersonalities) && g.botPersonalities.length > 0
          );
          const existingNames = new Set(
            data.botGroups.map((g) => (g.name || '').trim().toLowerCase())
          );
          const existingUuids = new Set(data.botGroups.map((g) => g.uuid).filter(Boolean));

          const extraGroups = buildInjectedGroups(
            hasInlinePersonalities,
            existingNames,
            existingUuids
          );

          if (extraGroups.length > 0) {
            data.botGroups = data.botGroups.concat(extraGroups);
            modified = true;
            injectedCount = extraGroups.length;
            mode = hasInlinePersonalities
              ? `groups+bots (+${extraGroups.length} groups)`
              : `group-headers (+${extraGroups.length} groups)`;
          }
        }
        // 2. Separate BotPersonalityService / ListBotPersonalities / GetBotGroup RPC (if split)
        else if (data && Array.isArray(data.botPersonalities)) {
          const existingUsers = new Set(
            data.botPersonalities.map((b) => (b.username || '').toLowerCase())
          );
          const requestedGroupUuid =
            (reqBodyJson && (reqBodyJson.botGroupUuid || reqBodyJson.groupUuid || reqBodyJson.uuid)) ||
            null;
          const extraBots = buildInjectedPersonalitiesFlat(existingUsers, requestedGroupUuid);
          if (extraBots.length > 0) {
            data.botPersonalities = data.botPersonalities.concat(extraBots);
            modified = true;
            injectedCount = extraBots.length;
            mode = `personalities (+${extraBots.length} bots)`;
          }
        }
        // 3. Single-group fetch returning { botGroup: { uuid, botPersonalities: [...] } }
        else if (data && data.botGroup && Array.isArray(data.botGroup.botPersonalities)) {
          const targetUuid = data.botGroup.uuid;
          const matched = (ARCHIVE_DATA.botGroups || []).find((g) => g.uuid === targetUuid);
          if (matched && data.botGroup.botPersonalities.length === 0) {
            data.botGroup.botPersonalities = matched.botPersonalities
              .filter((b) => SETTINGS.includeProfileOnly || b._hasSpeech)
              .map(sanitizeBotForChessCom);
            modified = true;
            injectedCount = data.botGroup.botPersonalities.length;
            mode = `single-group (+${injectedCount} bots)`;
          }
        }

        recordIntercept({
          endpoint,
          method: details.method,
          bytes: rawBytes.byteLength,
          keys: data && typeof data === 'object' ? Object.keys(data).slice(0, 6) : [],
          mode,
          injectedCount,
        });

        if (modified) {
          const outBytes = new TextEncoder().encode(JSON.stringify(data));
          filter.write(outBytes);
        } else {
          filter.write(rawBytes);
        }
      } catch (err) {
        console.warn('[Noxium] Passthrough after error on', endpoint, err);
        recordIntercept({
          endpoint,
          method: details.method,
          bytes: rawBytes.byteLength,
          keys: [],
          mode: `error: ${err.message}`,
          injectedCount: 0,
        });
        filter.write(rawBytes);
      }

      filter.close();
    };

    filter.onerror = () => {
      try {
        filter.close();
      } catch (_) {}
    };
  },
  {
    urls: [
      '*://api.chess.com/rpc/chesscom.bots.v1.*',
      '*://api.chess.com/rpc/*Bot*',
      '*://www.chess.com/callback/bot-personalities*',
    ],
  },
  ['blocking', 'requestBody']
);

browser.runtime.onMessage.addListener((msg) => {
  if (!msg || !msg.type) return;
  if (msg.type === 'GET_STATUS') {
    return ARCHIVE_LOAD_PROMISE.then(() => ({
      settings: SETTINGS,
      meta: ARCHIVE_DATA.meta || {},
      lastIntercepts: LAST_INTERCEPTS,
    }));
  }
});

browser.webRequest.onBeforeRequest.addListener(
  (details) => {
    if (!SETTINGS.enabled || details.method === 'OPTIONS') return;
    const m = details.url.match(/\/encrypted\/([^/?#]+)(?:\/|$)/i);
    if (!m) return;
    const slugLower = decodeURIComponent(m[1]).toLowerCase();
    const aliasSlug = SPEECH_ALIASES[slugLower];
    const localPath = LOCAL_SPEECH_FILES[aliasSlug || slugLower];
    if (!localPath) {
      if (!aliasSlug) return;
      recordIntercept({
        endpoint: `speech/${m[1]}`,
        method: details.method,
        bytes: 0,
        keys: ['alias_v2_speech'],
        mode: `speech-alias -> ${aliasSlug}`,
        injectedCount: 1,
      });
      return {
        redirectUrl: details.url.replace(/\/encrypted\/[^/?#]+/i, `/encrypted/${aliasSlug}`),
      };
    }
    recordIntercept({
      endpoint: `speech/${m[1]}`,
      method: details.method,
      bytes: 0,
      keys: ['local_v2_speech'],
      mode: `local-speech -> ${localPath}`,
      injectedCount: 1,
    });
    return { redirectUrl: browser.runtime.getURL(localPath) };
  },
  { urls: ['*://speech-assets.chess.com/encrypted/*'] },
  ['blocking']
);
