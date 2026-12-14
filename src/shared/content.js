'use strict';

(() => {
  const ext = globalThis.browser || globalThis.chrome;
  const DEFAULT_YEARS = ['2026', '2025', '2024', '2023', '2022', '2021', 'Extras'];
  const LIVE_DUAL_YEAR_GROUPS = new Set(['endgame heroes']);
  const LOCAL_SPEECH_DEFAULTS = {
    zotez: 'data/speech/Zotez.txt',
    zombianobot: 'data/speech/ZombianoBot.txt',
    zombiachtchi: 'data/speech/Zombiachtchi.txt',
    zombaru: 'data/speech/Zombaru.txt',
  };

  const LEAVE_MS = 140;
  const ENTER_STAGGER_MS = 28;
  const MAX_STAGGER = 12;
  const reduceMotionQuery = globalThis.matchMedia ? globalThis.matchMedia('(prefers-reduced-motion: reduce)') : null;
  let tabSwitchToken = 0;

  function prefersReducedMotion() {
    return Boolean(reduceMotionQuery && reduceMotionQuery.matches);
  }

  let enabled = true;
  let includeProfileOnly = true;
  let avatarCache = {};
  let archiveData = null;
  let localSpeechUrls = {};
  let speechAliases = {};
  let configReady = false;

  let availableTabs = DEFAULT_YEARS.slice();
  let activeTab = sessionStorage.getItem('cba_active_tab') || 'live';
  let searchQuery = '';
  let groupYearMap = new Map();
  let groupMetaMap = new Map();
  let observer = null;
  let rafScheduled = false;

  function clearStaleBotSessionCache() {
    try {
      const toRemove = [];
      for (let i = 0; i < sessionStorage.length; i++) {
        const k = sessionStorage.key(i);
        if (!k) continue;
        const low = k.toLowerCase();
        if (
          low.includes('bot-personalities') ||
          low.includes('bot-groups') ||
          low.includes('listbotgroups')
        ) {
          toRemove.push(k);
        }
      }
      for (const k of toRemove) sessionStorage.removeItem(k);
    } catch (_) {}
  }

  clearStaleBotSessionCache();

  function postConfigToPageHook() {
    if (!configReady) return;
    try {
      window.postMessage(
        {
          __cba: true,
          type: 'CBA_CONFIG',
          payload: {
            enabled,
            includeProfileOnly,
            avatarCache,
            archiveData,
            localSpeechUrls,
            speechAliases,
          },
        },
        window.location.origin
      );
    } catch (_) {}
  }

  window.addEventListener('message', (event) => {
    if (event.source !== window || !event.data || event.data.__cba !== true) return;
    if (event.data.type === 'CBA_REQUEST_CONFIG') {
      postConfigToPageHook();
    } else if (event.data.type === 'CBA_RECORD_INTERCEPT' && event.data.payload) {
      try {
        const res = ext.runtime.sendMessage({
          type: 'RECORD_INTERCEPT',
          info: event.data.payload,
        });
        if (res && typeof res.catch === 'function') res.catch(() => {});
      } catch (_) {}
    }
  });

  function sortTabLabels(labels) {
    const unique = new Map();
    for (const raw of labels) {
      const s = String(raw || '').trim();
      if (!s) continue;
      const low = s.toLowerCase();
      if (!unique.has(low)) unique.set(low, s);
    }
    return Array.from(unique.values()).sort((a, b) => {
      const aNum = /^\d{1,4}$/.test(a);
      const bNum = /^\d{1,4}$/.test(b);
      if (aNum && bNum) return Number(b) - Number(a);
      if (aNum) return -1;
      if (bNum) return 1;
      return a.localeCompare(b);
    });
  }

  async function initData() {
    const [storedRes, dataRes] = await Promise.allSettled([
      ext.storage.local.get(['enabled', 'includeProfileOnly', 'avatarCache']),
      fetch(ext.runtime.getURL('data/archived_bots.json')).then((r) => r.json()),
    ]);

    if (storedRes.status === 'fulfilled' && storedRes.value) {
      const stored = storedRes.value;
      if (typeof stored.enabled === 'boolean') enabled = stored.enabled;
      if (typeof stored.includeProfileOnly === 'boolean') {
        includeProfileOnly = stored.includeProfileOnly;
      }
      if (stored.avatarCache && typeof stored.avatarCache === 'object') {
        avatarCache = stored.avatarCache;
      }
    }

    const speechMap = {};
    const aliasMap = {};
    for (const [slug, relPath] of Object.entries(LOCAL_SPEECH_DEFAULTS)) {
      speechMap[slug] = ext.runtime.getURL(relPath);
    }

    if (dataRes.status === 'fulfilled' && dataRes.value) {
      archiveData = dataRes.value;
      const foundYears = [];
      for (const g of archiveData.botGroups || []) {
        const key = (g.name || '').trim().toLowerCase();
        const yearStr = String(g.year || '').trim();
        if (yearStr) foundYears.push(yearStr);
        groupYearMap.set(key, yearStr);
        groupMetaMap.set(key, {
          year: yearStr,
          count: (g.botPersonalities || []).length,
          speechCount: (g.botPersonalities || []).filter((b) => b._hasSpeech).length,
          botNames: (g.botPersonalities || []).map((b) => (b.name || '').toLowerCase()),
        });
        for (const b of g.botPersonalities || []) {
          if (b && b.username && b._localSpeech) {
            speechMap[b.username.toLowerCase()] = ext.runtime.getURL(b._localSpeech);
          }
          if (b && b.username && b._speechAlias) {
            aliasMap[b.username.toLowerCase()] = String(b._speechAlias).toLowerCase();
          }
        }
      }
      if (foundYears.length > 0) {
        availableTabs = sortTabLabels(foundYears);
        const tabsRow = document.querySelector('#cba-toolbar .cba-tabs');
        if (tabsRow) renderTabs(tabsRow);
      }
    } else if (dataRes.status === 'rejected') {
      console.error('[Noxium] Failed to load archived_bots.json:', dataRes.reason);
    }

    for (const [slug, target] of Object.entries(aliasMap)) {
      if (!speechMap[slug] && speechMap[target]) speechMap[slug] = speechMap[target];
    }
    speechAliases = aliasMap;
    localSpeechUrls = speechMap;
    configReady = true;
    postConfigToPageHook();
    scheduleApply();
  }

  function findAccordionContainer() {
    const firstAcc = document.querySelector('.bot-group-accordion-component');
    if (firstAcc && firstAcc.parentElement) return firstAcc.parentElement;
    return document.querySelector('.bot-group-list-scroll');
  }

  function getAccordionTitle(acc) {
    const titleEl = acc.querySelector('.bot-group-accordion-sectionTitle');
    if (!titleEl) return '';
    let text = '';
    for (const node of titleEl.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) text += node.textContent;
    }
    return (text || titleEl.textContent || '').trim();
  }

  function isTabSelected(tabId) {
    return String(activeTab).toLowerCase() === String(tabId).toLowerCase();
  }

  function renderTabs(tabsRow) {
    tabsRow.textContent = '';
    const tabs = [
      { id: 'live', label: 'Live' },
      { id: 'all', label: 'All' },
      ...availableTabs.map((y) => ({ id: y, label: y })),
    ];

    for (const t of tabs) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'cba-tab' + (isTabSelected(t.id) ? ' cba-tab-active' : '');
      btn.dataset.tab = t.id;
      btn.textContent = t.label;
      btn.addEventListener('click', () => {
        activeTab = t.id;
        sessionStorage.setItem('cba_active_tab', activeTab);
        for (const el of tabsRow.querySelectorAll('.cba-tab')) {
          el.classList.toggle('cba-tab-active', isTabSelected(el.dataset.tab));
        }
        if (btn.scrollIntoView) {
          btn.scrollIntoView({ block: 'nearest', inline: 'center', behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
        }
        switchTabAnimated();
      });
      tabsRow.appendChild(btn);
    }
  }

  function createSearchIcon() {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '2.25');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');
    svg.classList.add('cba-search-icon');

    const circle = document.createElementNS(ns, 'circle');
    circle.setAttribute('cx', '11');
    circle.setAttribute('cy', '11');
    circle.setAttribute('r', '7');

    const line = document.createElementNS(ns, 'line');
    line.setAttribute('x1', '16.65');
    line.setAttribute('y1', '16.65');
    line.setAttribute('x2', '21');
    line.setAttribute('y2', '21');

    svg.appendChild(circle);
    svg.appendChild(line);
    return svg;
  }

  function visibleAccordions() {
    return Array.from(document.querySelectorAll('.bot-group-accordion-component')).filter(
      (acc) => !acc.classList.contains('cba-hidden')
    );
  }

  function playEnter(acc, index) {
    acc.style.setProperty('--cba-i', String(Math.min(index, MAX_STAGGER)));
    acc.classList.remove('cba-entering');
    void acc.offsetWidth;
    acc.classList.add('cba-entering');
    const done = () => {
      acc.classList.remove('cba-entering');
      acc.style.removeProperty('--cba-i');
    };
    acc.addEventListener('animationend', done, { once: true });
    setTimeout(done, 320 + MAX_STAGGER * ENTER_STAGGER_MS);
  }

  function switchTabAnimated() {
    const token = ++tabSwitchToken;
    if (prefersReducedMotion()) {
      applyFilter({ animateAll: false });
      return;
    }
    const leaving = visibleAccordions();
    for (const acc of leaving) acc.classList.add('cba-leaving');
    setTimeout(() => {
      if (token !== tabSwitchToken) return;
      for (const acc of leaving) acc.classList.remove('cba-leaving');
      applyFilter({ animateAll: true });
    }, leaving.length ? LEAVE_MS : 0);
  }

  function ensureToolbar(container) {
    if (!enabled) {
      const old = document.getElementById('cba-toolbar');
      if (old) old.remove();
      return null;
    }

    let toolbar = document.getElementById('cba-toolbar');
    if (toolbar && toolbar.isConnected) return toolbar;

    toolbar = document.createElement('div');
    toolbar.id = 'cba-toolbar';

    const headerRow = document.createElement('div');
    headerRow.className = 'cba-header-row';

    const titleSpan = document.createElement('span');
    titleSpan.className = 'cba-brand';
    titleSpan.textContent = 'Noxium';

    const countSpan = document.createElement('span');
    countSpan.id = 'cba-count-badge';
    countSpan.className = 'cba-count';
    countSpan.textContent = '';

    headerRow.appendChild(titleSpan);
    headerRow.appendChild(countSpan);

    const tabsRow = document.createElement('div');
    tabsRow.className = 'cba-tabs';
    renderTabs(tabsRow);

    const searchWrap = document.createElement('div');
    searchWrap.className = 'cba-search-wrap';

    const searchInput = document.createElement('input');
    searchInput.type = 'search';
    searchInput.id = 'cba-search';
    searchInput.className = 'cba-search';
    searchInput.placeholder = 'Search bots or groups...';
    searchInput.value = searchQuery;

    const clearBtn = document.createElement('button');
    clearBtn.type = 'button';
    clearBtn.className = 'cba-search-clear' + (searchQuery ? '' : ' cba-hidden');
    clearBtn.setAttribute('aria-label', 'Clear search');
    clearBtn.textContent = '\u00d7';

    const syncClearBtn = () => {
      clearBtn.classList.toggle('cba-hidden', !searchInput.value);
    };

    searchInput.addEventListener('input', (e) => {
      searchQuery = e.target.value.trim().toLowerCase();
      syncClearBtn();
      applyFilter();
    });

    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && searchInput.value) {
        searchInput.value = '';
        searchQuery = '';
        syncClearBtn();
        applyFilter();
      }
    });

    clearBtn.addEventListener('click', () => {
      searchInput.value = '';
      searchQuery = '';
      syncClearBtn();
      applyFilter();
      searchInput.focus();
    });

    searchWrap.appendChild(createSearchIcon());
    searchWrap.appendChild(searchInput);
    searchWrap.appendChild(clearBtn);

    toolbar.appendChild(headerRow);
    toolbar.appendChild(tabsRow);
    toolbar.appendChild(searchWrap);

    const scrollParent = container.closest('.bot-group-list-scroll') || container.parentElement;
    if (scrollParent && scrollParent.parentElement) {
      scrollParent.parentElement.insertBefore(toolbar, scrollParent);
    } else {
      container.insertBefore(toolbar, container.firstChild);
    }

    return toolbar;
  }

  function decorateGroupBadge(acc, year) {
    const titleEl = acc.querySelector('.bot-group-accordion-sectionTitle');
    if (!titleEl || !year) return;
    if (titleEl.querySelector('.cba-year-pill')) return;
    const pill = document.createElement('span');
    const isCustomTab = !/^\d{1,4}$/.test(String(year));
    pill.className = 'cba-year-pill' + (isCustomTab ? ' cba-year-pill-custom' : '');
    pill.textContent = year;
    titleEl.appendChild(pill);
  }

  function applyFilter(opts) {
    const animateAll = Boolean(opts && opts.animateAll);
    const animate = !prefersReducedMotion();
    document.documentElement.classList.toggle('cba-on', enabled);
    const container = findAccordionContainer();
    if (!container) return;

    ensureToolbar(container);

    const accordions = Array.from(document.querySelectorAll('.bot-group-accordion-component'));
    let visibleGroups = 0;
    let archiveGroupsFound = 0;
    let enterIndex = 0;

    for (const acc of accordions) {
      const rowWrapper = acc.closest('[data-group-uuid]') || acc.parentElement || acc;
      if (!enabled) {
        rowWrapper.classList.remove('cba-hidden');
        acc.classList.remove('cba-hidden');
        continue;
      }

      const rawTitle = getAccordionTitle(acc);
      const key = rawTitle.toLowerCase();
      const archiveYear = groupYearMap.get(key) || null;
      const isDualLive = LIVE_DUAL_YEAR_GROUPS.has(key);
      const isArchiveOnly = Boolean(archiveYear) && !isDualLive;

      if (archiveYear) {
        archiveGroupsFound++;
        if (isArchiveOnly) decorateGroupBadge(acc, archiveYear);
      }

      let tabMatch = true;
      if (isTabSelected('live')) {
        tabMatch = !isArchiveOnly;
      } else if (isTabSelected('all')) {
        tabMatch = true;
      } else {
        tabMatch = Boolean(archiveYear) && archiveYear.toLowerCase() === String(activeTab).toLowerCase();
      }

      let searchMatch = true;
      if (searchQuery) {
        const meta = groupMetaMap.get(key);
        const domBotNames = Array.from(acc.querySelectorAll('[data-bot-selection-name]')).map(
          (el) => (el.getAttribute('data-bot-selection-name') || '').toLowerCase()
        );
        const allText = [key, ...(meta ? meta.botNames : []), ...domBotNames].join(' ');
        searchMatch = allText.includes(searchQuery);
      }

      const show = searchQuery ? searchMatch : tabMatch;
      const wasHidden = acc.classList.contains('cba-hidden');
      rowWrapper.classList.toggle('cba-hidden', !show);
      acc.classList.toggle('cba-hidden', !show);
      if (show) {
        visibleGroups++;
        if (animate && (animateAll || wasHidden)) playEnter(acc, enterIndex++);
      }
    }

    const featuredCard = document.querySelector(
      '.bot-group-list-event-group, .featured-bot-group-bot-selection-container'
    );
    if (featuredCard && featuredCard.parentElement) {
      const hideFeatured = enabled && !isTabSelected('live') && !isTabSelected('all') && !searchQuery;
      featuredCard.classList.toggle('cba-hidden', hideFeatured);
    }

    const badge = document.getElementById('cba-count-badge');
    if (badge) {
      if (searchQuery) {
        badge.textContent = `${visibleGroups} match${visibleGroups === 1 ? '' : 'es'}`;
      } else if (archiveGroupsFound === 0) {
        badge.textContent = 'Reload to sync';
      } else {
        badge.textContent = `${visibleGroups} group${visibleGroups === 1 ? '' : 's'}`;
      }
    }
  }

  function scheduleApply() {
    if (rafScheduled) return;
    rafScheduled = true;
    requestAnimationFrame(() => {
      rafScheduled = false;
      applyFilter();
    });
  }

  function startObserver() {
    if (observer) return;
    observer = new MutationObserver(() => {
      scheduleApply();
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
    });
    scheduleApply();
  }

  ext.storage.onChanged.addListener((changes, area) => {
    if (area !== 'local') return;
    let push = false;
    if (changes.enabled) {
      enabled = Boolean(changes.enabled.newValue);
      push = true;
      scheduleApply();
    }
    if (changes.includeProfileOnly) {
      includeProfileOnly = Boolean(changes.includeProfileOnly.newValue);
      push = true;
    }
    if (changes.avatarCache && changes.avatarCache.newValue) {
      avatarCache = changes.avatarCache.newValue;
      push = true;
    }
    if (push) postConfigToPageHook();
  });

  initData();
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', startObserver, { once: true });
  } else {
    startObserver();
  }
})();
