/* Noxium: Toolbar Popup */
'use strict';

async function refresh() {
  try {
    const status = await browser.runtime.sendMessage({ type: 'GET_STATUS' });
    if (!status) return;

    document.getElementById('s-groups').textContent = status.meta.groupCount ?? '-';
    document.getElementById('s-bots').textContent = status.meta.botCount ?? '-';
    document.getElementById('s-speech').textContent = status.meta.speechBotCount ?? '-';

    document.getElementById('chk-enabled').checked = Boolean(status.settings.enabled);
    document.getElementById('chk-profile-only').checked = Boolean(
      status.settings.includeProfileOnly
    );

    const logEl = document.getElementById('rpc-log');
    if (status.lastIntercepts && status.lastIntercepts.length > 0) {
      logEl.textContent = status.lastIntercepts
        .map(
          (x) =>
            `[${x.time}] ${x.method} ${x.endpoint} (${x.bytes}B)\n  mode: ${x.mode}\n  keys: ${(x.keys || []).join(', ')}`
        )
        .join('\n\n');
    }
  } catch (err) {
    document.getElementById('rpc-log').textContent = 'Error reading status: ' + err.message;
  }
}

document.getElementById('chk-enabled').addEventListener('change', (e) => {
  browser.storage.local.set({ enabled: e.target.checked });
});

document.getElementById('chk-profile-only').addEventListener('change', (e) => {
  browser.storage.local.set({ includeProfileOnly: e.target.checked });
});

document.getElementById('btn-reload').addEventListener('click', async () => {
  const tabs = await browser.tabs.query({ active: true, currentWindow: true });
  if (tabs[0] && tabs[0].url && tabs[0].url.includes('chess.com/play/computer')) {
    await browser.tabs.reload(tabs[0].id, { bypassCache: true });
  } else {
    await browser.tabs.create({ url: 'https://www.chess.com/play/computer' });
  }
  window.close();
});

try {
  const verEl = document.getElementById('ver');
  const v = browser.runtime.getManifest().version || '';
  verEl.textContent = v ? 'v' + v : '';
} catch (err) {
  document.getElementById('ver').textContent = '';
}

refresh();
