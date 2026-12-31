(() => {
  'use strict';
  const by = id => document.getElementById(id), server = document.querySelector('[data-server]').dataset.server, parts = ['key-wait', 'key-ready', 'key-form'], wrong = by('key-wrong'), note = by('key-note');
  const session = new URLSearchParams(location.search).get('session_id') || '';
  const show = id => parts.forEach(p => { by(p).hidden = p !== id; });
  const problem = words => { wrong.hidden = !words; wrong.firstElementChild.textContent = words || ''; if (words) { note.textContent = ''; wrong.scrollIntoView({ block: 'nearest' }); } };
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const NO_NET = { number: 0, say: 'I can’t reach the server at the moment. Please check your internet connection and try again.' };
  let mine = null;
  async function ask(path, body) {
    const stop = new AbortController(), t = setTimeout(() => stop.abort(), 15000);
    try {
      const r = await fetch(server + path, body ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal: stop.signal } : { signal: stop.signal, cache: 'no-store' });
      const o = await r.json(); return r.ok ? o : { ...NO_NET, number: 18, ...o, failed: true };
    } catch { return { ...NO_NET, failed: true }; } finally { clearTimeout(t); }
  }
  const longDay = d => new Date(d + 'T12:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
  function ready(o) {
    mine = { email: o.email, key: o.key }; const half = o.key.length >> 1, big = by('key-big'); big.textContent = '';
    for (const p of [o.key.slice(0, half + 1), o.key.slice(half + 1)]) { const s = document.createElement('span'); s.textContent = p; big.append(s, document.createElement('wbr')); }
    by('key-mail').textContent = o.email; by('key-until').textContent = o.until ? `The test version works until ${longDay(o.until)}.` : ''; problem(''); show('key-ready');
  }
  async function wait() {
    show('key-wait'); const began = Date.now();
    for (let n = 0; ; n++) {
      const o = await ask('/key?session=' + encodeURIComponent(session));
      if (!o.failed) return ready(o);
      if (o.number === 17) { show('key-form'); by('key-form-words').textContent = o.say; return; }
      if (![0, 16, 18].includes(o.number)) { parts.forEach(p => { by(p).hidden = true; }); return problem(o.say); }
      const s = (Date.now() - began) / 1000;
      if (s > 20) by('key-wait-words').textContent = 'It’s taking a little longer than usual. Your order isn’t lost, please leave this page open.';
      if (s > 60) problem('Your key still hasn’t arrived. This page keeps looking for it. If nothing happens in the next minutes, please write to me and I’ll send it to you.');
      await sleep(s < 30 ? 2000 : s < 300 ? 5000 : 30000);
    }
  }
  async function download(button, pair) {
    const old = button.textContent; button.disabled = true; button.textContent = 'One moment'; problem('');
    const o = await ask('/download', pair); button.disabled = false; button.textContent = old;
    if (o.failed) return problem(o.say);
    note.textContent = 'The download starts now. It’s a big file, so it can take a while.'; location.assign(o.link);
  }
  const copy = async (text, words) => { try { await navigator.clipboard.writeText(text); note.textContent = words; } catch { getSelection().selectAllChildren(by('key-big')); note.textContent = 'Please copy the key by hand, I’ve marked it for you.'; } };
  by('key-copy').addEventListener('click', () => copy(mine.key, 'Your key is copied.'));
  document.querySelector('[data-download]').addEventListener('click', e => download(e.currentTarget, mine));
  by('key-send').addEventListener('click', async () => {
    const text = `My key for my BTO Studio: ${mine.key}\nMy email for it: ${mine.email}\nDownload on a Windows computer: https://www.ammonlim.com/try/key/`;
    if (navigator.share) { try { await navigator.share({ title: 'My key for my BTO Studio', text }); return; } catch (e) { if (e && e.name === 'AbortError') return; } }
    copy(text, 'Your key and the link are copied. Paste them into a message to yourself.');
  });
  document.querySelector('#key-form form').addEventListener('submit', e => {
    e.preventDefault(); const pair = { email: by('key-email').value.trim(), key: by('key-key').value.trim() };
    if (!pair.email || !pair.key) { problem('Please fill in your email and your key.'); by(pair.email ? 'key-key' : 'key-email').focus(); return; }
    download(e.submitter || e.target.querySelector('button'), pair);
  });
  // on a Mac the same words as on a phone, the installer would be of no use there
  const platform = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '';
  if (/^mac/i.test(platform)) document.querySelector('[data-server]').classList.add('key-elsewhere');
  document.querySelectorAll('[data-setup]').forEach(a => a.addEventListener('click', () => { problem(''); note.textContent = 'The small file goes into your Downloads folder. Open it there and it does the rest.'; }));
  if (session) wait(); else show('key-form');
})();
