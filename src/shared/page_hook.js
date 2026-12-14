'use strict';

(() => {
  if (window.__cbaPageHookInstalled) return;
  window.__cbaPageHookInstalled = true;

  let CONFIG = null;
  let resolveConfigReady = null;
  const configReadyPromise = new Promise((resolve) => {
    resolveConfigReady = resolve;
    setTimeout(() => resolve(CONFIG), 5000);
  });

  window.addEventListener('message', (event) => {
    if (event.source !== window || !event.data || event.data.__cba !== true) return;
    if (event.data.type === 'CBA_CONFIG' && event.data.payload) {
      CONFIG = event.data.payload;
      if (resolveConfigReady) {
        const fn = resolveConfigReady;
        resolveConfigReady = null;
        fn(CONFIG);
      }
    }
  });

  try {
    window.postMessage({ __cba: true, type: 'CBA_REQUEST_CONFIG' }, window.location.origin);
  } catch (_) {}

  function reportIntercept(info) {
    try {
      window.postMessage(
        { __cba: true, type: 'CBA_RECORD_INTERCEPT', payload: info },
        window.location.origin
      );
    } catch (_) {}
  }

  function resolveAbsUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== 'string') return '';
    try {
      return new URL(rawUrl, window.location.href).href;
    } catch (_) {
      return rawUrl;
    }
  }

  function isBotCatalogUrl(rawUrl) {
    const abs = resolveAbsUrl(rawUrl);
    if (!abs) return false;
    return (
      /https?:\/\/api\.chess\.com\/rpc\/chesscom\.bots\.v1\./i.test(abs) ||
      /https?:\/\/api\.chess\.com\/rpc\/[^?#]*Bot/i.test(abs) ||
      /https?:\/\/www\.chess\.com\/callback\/bot-personalities/i.test(abs)
    );
  }

  function extractSpeechSlug(rawUrl) {
    const abs = resolveAbsUrl(rawUrl);
    if (!abs) return null;
    const m = abs.match(/https?:\/\/speech-assets\.chess\.com\/encrypted\/([^/?#]+)(?:\/|$)/i);
    if (!m) return null;
    try {
      return decodeURIComponent(m[1]).toLowerCase();
    } catch (_) {
      return m[1].toLowerCase();
    }
  }

  function swapSpeechSlug(rawUrl, newSlug) {
    const abs = resolveAbsUrl(rawUrl) || rawUrl;
    return abs.replace(/(speech-assets\.chess\.com\/encrypted\/)[^/?#]+/i, '$1' + encodeURIComponent(newSlug));
  }

  function sanitizeBotForChessCom(bot, avatarCache) {
    const clean = Object.assign({}, bot);
    const cachedAv = avatarCache && avatarCache[(clean.username || '').toLowerCase()];
    if (cachedAv && (!clean.imageUrl || clean.imageUrl.includes('noavatar'))) {
      clean.imageUrl = cachedAv;
      if (!clean.avatarWithoutBackground) clean.avatarWithoutBackground = cachedAv;
    }
    for (const k of Object.keys(clean)) {
      if (k.startsWith('_')) delete clean[k];
    }
    return clean;
  }

  function buildInjectedGroups(cfg, includePersonalities, existingNamesLower, existingUuids) {
    const out = [];
    const groups = (cfg.archiveData && cfg.archiveData.botGroups) || [];
    for (const g of groups) {
      const nameKey = (g.name || '').trim().toLowerCase();
      if (existingNamesLower.has(nameKey) || existingUuids.has(g.uuid)) continue;

      const filteredBots = (g.botPersonalities || [])
        .filter((b) => cfg.includeProfileOnly || b._hasSpeech)
        .map((b) => sanitizeBotForChessCom(b, cfg.avatarCache));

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

  function buildInjectedPersonalitiesFlat(cfg, existingUsernamesLower, requestedGroupUuid) {
    const out = [];
    const groups = (cfg.archiveData && cfg.archiveData.botGroups) || [];
    for (const g of groups) {
      if (requestedGroupUuid && g.uuid !== requestedGroupUuid) continue;
      for (const b of g.botPersonalities || []) {
        if (!cfg.includeProfileOnly && !b._hasSpeech) continue;
        if (existingUsernamesLower.has((b.username || '').toLowerCase())) continue;
        const clean = sanitizeBotForChessCom(b, cfg.avatarCache);
        clean.groupUuid = g.uuid;
        out.push(clean);
      }
    }
    return out;
  }

  function parseJsonSafe(raw) {
    if (!raw || typeof raw !== 'string') return null;
    try {
      return JSON.parse(raw);
    } catch (_) {
      return null;
    }
  }

  function mergeCatalogText(rawText, url, method, reqBodyStr, cfg) {
    if (!cfg || !cfg.enabled || !cfg.archiveData || !rawText) {
      return { modified: false, text: rawText };
    }
    const endpoint = String(url).split('?')[0].split('/').slice(-2).join('/');
    const reqBodyJson = parseJsonSafe(reqBodyStr);

    try {
      const data = JSON.parse(rawText);
      let modified = false;
      let injectedCount = 0;
      let mode = 'passthrough';

      if (data && Array.isArray(data.botGroups)) {
        const hasInlinePersonalities = data.botGroups.some(
          (g) => Array.isArray(g.botPersonalities) && g.botPersonalities.length > 0
        );
        const existingNames = new Set(
          data.botGroups.map((g) => (g.name || '').trim().toLowerCase())
        );
        const existingUuids = new Set(data.botGroups.map((g) => g.uuid).filter(Boolean));
        const extraGroups = buildInjectedGroups(
          cfg,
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
      } else if (data && Array.isArray(data.botPersonalities)) {
        const existingUsers = new Set(
          data.botPersonalities.map((b) => (b.username || '').toLowerCase())
        );
        const requestedGroupUuid =
          (reqBodyJson && (reqBodyJson.botGroupUuid || reqBodyJson.groupUuid || reqBodyJson.uuid)) ||
          null;
        const extraBots = buildInjectedPersonalitiesFlat(cfg, existingUsers, requestedGroupUuid);
        if (extraBots.length > 0) {
          data.botPersonalities = data.botPersonalities.concat(extraBots);
          modified = true;
          injectedCount = extraBots.length;
          mode = `personalities (+${extraBots.length} bots)`;
        }
      } else if (data && data.botGroup && Array.isArray(data.botGroup.botPersonalities)) {
        const targetUuid = data.botGroup.uuid;
        const matched = ((cfg.archiveData && cfg.archiveData.botGroups) || []).find(
          (g) => g.uuid === targetUuid
        );
        if (matched && data.botGroup.botPersonalities.length === 0) {
          data.botGroup.botPersonalities = matched.botPersonalities
            .filter((b) => cfg.includeProfileOnly || b._hasSpeech)
            .map((b) => sanitizeBotForChessCom(b, cfg.avatarCache));
          modified = true;
          injectedCount = data.botGroup.botPersonalities.length;
          mode = `single-group (+${injectedCount} bots)`;
        }
      }

      reportIntercept({
        endpoint,
        method: method || 'GET',
        bytes: rawText.length,
        keys: data && typeof data === 'object' ? Object.keys(data).slice(0, 6) : [],
        mode,
        injectedCount,
      });

      if (modified) {
        return { modified: true, text: JSON.stringify(data), data };
      }
      return { modified: false, text: rawText, data };
    } catch (err) {
      reportIntercept({
        endpoint,
        method: method || 'GET',
        bytes: rawText.length,
        keys: [],
        mode: `error: ${err.message}`,
        injectedCount: 0,
      });
      return { modified: false, text: rawText };
    }
  }

  const origFetch = window.fetch.bind(window);
  window.fetch = async function (input, init) {
    const reqUrl =
      typeof input === 'string'
        ? input
        : input instanceof URL
          ? input.href
          : input && typeof input.url === 'string'
            ? input.url
            : '';
    const method = (
      (init && init.method) ||
      (input && typeof input === 'object' && input.method) ||
      'GET'
    ).toUpperCase();

    if (method === 'OPTIONS') {
      return origFetch(input, init);
    }

    const speechSlug = extractSpeechSlug(reqUrl);
    if (speechSlug) {
      const cfg = CONFIG || (await configReadyPromise);
      const localUrl = cfg && cfg.enabled && cfg.localSpeechUrls && cfg.localSpeechUrls[speechSlug];
      if (localUrl) {
        reportIntercept({
          endpoint: `speech/${speechSlug}`,
          method,
          bytes: 0,
          keys: ['local_v2_speech'],
          mode: `local-speech -> ${speechSlug}.txt`,
          injectedCount: 1,
        });
        return origFetch(localUrl);
      }
      const aliasSlug = cfg && cfg.enabled && cfg.speechAliases && cfg.speechAliases[speechSlug];
      if (aliasSlug) {
        reportIntercept({
          endpoint: `speech/${speechSlug}`,
          method,
          bytes: 0,
          keys: ['alias_v2_speech'],
          mode: `speech-alias -> ${aliasSlug}`,
          injectedCount: 1,
        });
        return origFetch(swapSpeechSlug(reqUrl, aliasSlug), init);
      }
      return origFetch(input, init);
    }

    if (!isBotCatalogUrl(reqUrl)) {
      return origFetch(input, init);
    }

    const reqBodyStr = init && typeof init.body === 'string' ? init.body : '';
    const [resp, cfg] = await Promise.all([origFetch(input, init), CONFIG ? Promise.resolve(CONFIG) : configReadyPromise]);

    if (!cfg || !cfg.enabled || !resp.ok) {
      return resp;
    }

    try {
      const rawText = await resp.clone().text();
      const merged = mergeCatalogText(rawText, reqUrl, method, reqBodyStr, cfg);
      if (!merged.modified) return resp;

      const headers = new Headers(resp.headers);
      headers.delete('content-length');
      headers.delete('content-encoding');
      return new Response(merged.text, {
        status: resp.status,
        statusText: resp.statusText,
        headers,
      });
    } catch (_) {
      return resp;
    }
  };

  const origXhrOpen = XMLHttpRequest.prototype.open;
  const origXhrSend = XMLHttpRequest.prototype.send;
  const respTextDesc = Object.getOwnPropertyDescriptor(XMLHttpRequest.prototype, 'responseText');
  const respDesc = Object.getOwnPropertyDescriptor(XMLHttpRequest.prototype, 'response');

  XMLHttpRequest.prototype.open = function (method, url, async, user, password) {
    this._cbaMethod = String(method || 'GET').toUpperCase();
    this._cbaUrl = typeof url === 'string' ? url : String(url || '');
    this._cbaPatched = null;

    const speechSlug = extractSpeechSlug(this._cbaUrl);
    if (speechSlug && CONFIG && CONFIG.enabled && CONFIG.localSpeechUrls && CONFIG.localSpeechUrls[speechSlug]) {
      const localUrl = CONFIG.localSpeechUrls[speechSlug];
      reportIntercept({
        endpoint: `speech/${speechSlug}`,
        method: this._cbaMethod,
        bytes: 0,
        keys: ['local_v2_speech'],
        mode: `local-speech (xhr) -> ${speechSlug}.txt`,
        injectedCount: 1,
      });
      return origXhrOpen.call(this, method, localUrl, async !== false, user, password);
    }
    const xhrAlias = speechSlug && CONFIG && CONFIG.enabled && CONFIG.speechAliases && CONFIG.speechAliases[speechSlug];
    if (xhrAlias) {
      return origXhrOpen.call(this, method, swapSpeechSlug(this._cbaUrl, xhrAlias), async !== false, user, password);
    }

    return origXhrOpen.apply(this, arguments);
  };

  function getPatchedXhrResult(xhr) {
    if (xhr._cbaPatched !== null) return xhr._cbaPatched;
    if (xhr.readyState !== 4 || xhr.status < 200 || xhr.status >= 300) return null;

    let rawText = '';
    if (xhr.responseType === '' || xhr.responseType === 'text') {
      rawText = respTextDesc ? respTextDesc.get.call(xhr) : '';
    } else if (xhr.responseType === 'json') {
      const rawObj = respDesc ? respDesc.get.call(xhr) : null;
      if (rawObj) rawText = JSON.stringify(rawObj);
    } else {
      return null;
    }

    xhr._cbaPatched = mergeCatalogText(
      rawText,
      xhr._cbaUrl,
      xhr._cbaMethod,
      xhr._cbaReqBody || '',
      CONFIG
    );
    return xhr._cbaPatched;
  }

  XMLHttpRequest.prototype.send = function (body) {
    if (this._cbaMethod !== 'OPTIONS' && isBotCatalogUrl(this._cbaUrl)) {
      this._cbaReqBody = typeof body === 'string' ? body : '';

      if (respTextDesc) {
        Object.defineProperty(this, 'responseText', {
          configurable: true,
          get: () => {
            const patched = getPatchedXhrResult(this);
            if (patched && patched.modified) return patched.text;
            return respTextDesc.get.call(this);
          },
        });
      }
      if (respDesc) {
        Object.defineProperty(this, 'response', {
          configurable: true,
          get: () => {
            const patched = getPatchedXhrResult(this);
            if (patched && patched.modified) {
              return this.responseType === 'json' ? patched.data : patched.text;
            }
            return respDesc.get.call(this);
          },
        });
      }

      if (!CONFIG) {
        const self = this;
        const sendArgs = arguments;
        configReadyPromise.then(() => {
          origXhrSend.apply(self, sendArgs);
        });
        return;
      }
    }
    return origXhrSend.apply(this, arguments);
  };
})();
