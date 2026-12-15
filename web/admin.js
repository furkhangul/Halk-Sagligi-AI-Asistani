/* Halk Sağlığı Asistanı: yönetim paneli */
'use strict';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const ICONS = {
  home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>',
  docs: '<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/>',
  users: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 1v3M12 20v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M1 12h3M20 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/>',
  key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6M15.5 7.5l3 3L22 7l-3-3"/>',
  chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
  redo: '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/><path d="M21 3v5h-5"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  warn: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
};
const I = (n, cls = 'icon') => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n]}</svg>`;

async function api(path, { method = 'GET', body, raw } = {}) {
  const opts = { method, headers: {} };
  if (method !== 'GET') opts.headers['X-HS'] = '1';
  if (raw !== undefined) opts.body = raw;
  else if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  const r = await fetch(path, opts);
  let data = {};
  try { data = await r.json(); } catch { /* boş */ }
  if (!r.ok) {
    const e = new Error(data.error || 'İstek başarısız'); e.status = r.status; e.data = data;
    if (r.status === 401 && !path.startsWith('/api/auth')) { boot(); }
    if (data.must_change) { renderChangePassword(true); }
    throw e;
  }
  return data;
}
let toastT;
function toast(msg, err) {
  const t = $('toast'); t.classList.toggle('err', !!err);
  t.innerHTML = I(err ? 'warn' : 'check', 'icon-sm') + esc(msg); t.classList.add('show');
  clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('show'), err ? 4500 : 2200);
}
const announce = (t) => { $('announce').textContent = ''; setTimeout(() => { $('announce').textContent = t; }, 50); };
const fmtSize = b => !b ? '—' : b < 1048576 ? Math.max(1, Math.round(b / 1024)) + ' KB' : (b / 1048576).toFixed(1) + ' MB';
const fmtNum = n => (n || 0).toLocaleString('tr-TR');
const fmtDate = ts => ts ? new Date(ts * 1000).toLocaleDateString('tr-TR') : '—';

// Tema: sohbet sayfasıyla ortak (yalnızca açık / koyu)
const themePref = () => { try { return JSON.parse(localStorage.getItem('hs.prefs') || '{}').theme; } catch { return null; } };
const effTheme = () => { const t = themePref(); return t === 'light' || t === 'dark' ? t : (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'); };
function applyTheme() {
  const t = effTheme(); document.documentElement.dataset.theme = t;
  const b = document.getElementById('themeBtn');
  if (b) b.innerHTML = (t === 'dark' ? I('sun') + 'Açık tema' : I('moon') + 'Koyu tema');
}
function toggleTheme() {
  try { localStorage.setItem('hs.prefs', JSON.stringify({ theme: effTheme() === 'dark' ? 'light' : 'dark' })); } catch { /* */ }
  applyTheme();
}
applyTheme();

document.querySelectorAll('dialog').forEach(d => {
  d.addEventListener('click', e => { if (e.target === d) d.close(); });
  d.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => d.close()));
});
function confirmBox(text, yes = 'Sil') {
  return new Promise(resolve => {
    const d = $('confirmDlg'); $('confirmText').textContent = text; $('confirmYes').textContent = yes;
    const done = (v) => { d.close(); resolve(v); };
    $('confirmYes').onclick = () => done(true); $('confirmNo').onclick = () => done(false);
    d.onclose = () => resolve(false);
    d.showModal(); $('confirmNo').focus();
  });
}

/* ---------- Giriş ---------- */
function renderLogin(error) {
  document.title = 'Yönetici girişi · Halk Sağlığı Asistanı';
  $('app').innerHTML = `<main class="center" id="main"><div class="card auth-card">
    <img src="/static/logo.svg?v=3" alt="" width="48" height="48">
    <h1>Yönetici girişi</h1><p>Halk Sağlığı Asistanı yönetim paneli</p>
    ${error ? `<div class="alert alert-danger" role="alert">${I('warn')}<span>${esc(error)}</span></div>` : ''}
    <form id="loginForm" novalidate>
      <div class="field"><label for="u">Kullanıcı adı</label><input class="input" id="u" autocomplete="username" required></div>
      <div class="field"><label for="p">Şifre</label><input class="input" id="p" type="password" autocomplete="current-password" required></div>
      <button class="btn btn-primary btn-block" type="submit">Giriş yap</button>
    </form>
    <p class="hint back-link"><a href="/">Sohbete dön</a></p></div></main>`;
  $('u').focus();
  $('loginForm').addEventListener('submit', async (e) => {
    e.preventDefault(); const btn = e.target.querySelector('button'); btn.disabled = true;
    try {
      const r = await api('/api/auth/admin', { method: 'POST', body: { username: $('u').value, password: $('p').value } });
      if (r.must_change) renderChangePassword(true); else boot();
    } catch (err) { renderLogin(err.message); }
  });
}
function passwordForm(forced) {
  return `<form id="pwForm" novalidate>
    <div class="field"><label for="cur">Mevcut şifre</label><input class="input" id="cur" type="password" autocomplete="current-password" required></div>
    <div class="field"><label for="new1">Yeni şifre</label><input class="input" id="new1" type="password" autocomplete="new-password" required aria-describedby="pwHint">
      <p class="hint" id="pwHint">En az 10 karakter; küçük harf, büyük harf, rakam ve sembolden en az üçü.</p></div>
    <div class="field"><label for="new2">Yeni şifre (tekrar)</label><input class="input" id="new2" type="password" autocomplete="new-password" required></div>
    <p class="error-text" id="pwErr" role="alert"></p>
    <button class="btn btn-primary ${forced ? 'btn-block' : ''}" type="submit">Şifreyi değiştir</button></form>`;
}
function bindPasswordForm(onDone) {
  $('pwForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    if ($('new1').value !== $('new2').value) { $('pwErr').textContent = 'Yeni şifreler aynı değil.'; $('new2').focus(); return; }
    const btn = e.target.querySelector('button'); btn.disabled = true;
    try { await api('/api/admin/password', { method: 'POST', body: { current: $('cur').value, new: $('new1').value } }); toast('Şifre değiştirildi'); onDone(); }
    catch (err) { $('pwErr').textContent = err.message; btn.disabled = false; }
  });
}
function renderChangePassword(forced) {
  $('app').innerHTML = `<main class="center" id="main"><div class="card auth-card">
    <img src="/static/logo.svg?v=3" alt="" width="48" height="48">
    <h1>Yeni şifre belirleyin</h1>
    <div class="alert alert-warn">${I('warn')}<span>Varsayılan şifre (admin) ile devam edilemez. Sistem internete açık olduğu için güçlü bir şifre belirlemeniz gerekiyor.</span></div>
    ${passwordForm(true)}</div></main>`;
  $('cur').focus();
  bindPasswordForm(boot);
}

/* ---------- Kabuk ---------- */
const PAGES = [
  ['genel', 'Genel bakış', 'home'], ['dokumanlar', 'Dokümanlar', 'docs'], ['kullanicilar', 'Kullanıcılar', 'users'],
  ['ayarlar', 'Ayarlar', 'gear'], ['hesap', 'Hesap', 'key'],
];
function renderShell() {
  $('app').innerHTML = `<div class="shell">
    <nav class="nav" aria-label="Yönetim menüsü">
      <div class="brand"><img src="/static/logo.svg?v=3" alt="" width="32" height="32"><div><strong>Halk Sağlığı</strong><span>Yönetim paneli</span></div></div>
      <ul>${PAGES.map(([id, t, ic]) => `<li><a href="#${id}" data-page="${id}">${I(ic)}${t}</a></li>`).join('')}</ul>
      <div class="bottom"><a href="/">${I('chat')}Sohbete dön</a><button id="themeBtn"></button><button id="logout">${I('logout')}Çıkış yap</button></div>
    </nav>
    <main class="content" id="main" tabindex="-1"></main></div>`;
  $('themeBtn').addEventListener('click', toggleTheme); applyTheme();
  $('logout').addEventListener('click', async () => { try { await api('/api/auth/logout', { method: 'POST', body: {} }); } catch { /* */ } location.href = '/admin'; });
}
let pollT = null;
async function route() {
  clearInterval(pollT); pollT = null;
  const page = (location.hash.slice(1) || 'genel');
  const found = PAGES.find(p => p[0] === page) || PAGES[0];
  document.querySelectorAll('.nav [data-page]').forEach(a => { if (a.dataset.page === found[0]) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  document.title = found[1] + ' · Yönetim paneli';
  const main = $('main'); main.innerHTML = '<p class="hint">Yükleniyor…</p>';
  try { await ({ genel: pageOverview, dokumanlar: pageDocs, kullanicilar: pageUsers, ayarlar: pageSettings, hesap: pageAccount })[found[0]](main); }
  catch (err) { if (err.status !== 401 && !err.data?.must_change) main.innerHTML = `<div class="alert alert-danger" role="alert">${I('warn')}<span>${esc(err.message)}</span></div>`; }
}
window.addEventListener('hashchange', () => { route(); $('main') && $('main').focus(); });

/* ---------- Genel bakış ---------- */
const MODE_NAMES = { dokuman: 'Kurum dokümanından', genel: 'Genel bilgiyle', ek: 'Kullanıcının eklediği dosyadan', bulunamadi: 'Bulunamadı (katı mod)', yok: 'Doküman yokken' };
const VERIFY_NAMES = { ok: 'Kaynaklarla doğrulandı', warn: 'Uyarı verildi', unknown: 'Doğrulanamadı', general: 'Genel bilgi (doğrulanamaz)', image: 'Fotoğraf (doğrulanamaz)', fixed: 'Sabit cevap' };
function breakdown(obj, names) {
  const total = Object.values(obj).reduce((a, b) => a + b, 0) || 1;
  const rows = Object.entries(obj).sort((a, b) => b[1] - a[1]);
  if (!rows.length) return '<p class="hint">Henüz veri yok.</p>';
  return `<ul class="breakdown">${rows.map(([k, v]) => `<li><div class="row"><span>${esc(names[k] || k)}</span><b>${fmtNum(v)} · %${Math.round(v / total * 100)}</b></div>
    <div class="meter" aria-hidden="true"><i data-w="${(v / total * 100).toFixed(1)}"></i></div></li>`).join('')}</ul>`;
}
async function pageOverview(main) {
  const s = await api('/api/admin/stats');
  const max = Math.max(1, ...s.daily.map(d => d.count));
  const okRate = s.verify.ok ? Math.round(s.verify.ok / ((s.verify.ok || 0) + (s.verify.warn || 0) + (s.verify.unknown || 0)) * 100) : null;
  main.innerHTML = `<div class="page-head"><div><h1>Genel bakış</h1><p>Son 90 günün kullanım özeti. Soruların metni gizlilik için kaydedilmez.</p></div></div>
  <div class="stats">
    <div class="stat"><div class="k">Son 7 gün soru</div><div class="v">${fmtNum(s.chats_7d)}</div><div class="s">90 günde ${fmtNum(s.chats_90d)}</div></div>
    <div class="stat"><div class="k">Kayıtlı kullanıcı</div><div class="v">${fmtNum(s.users)}</div><div class="s">Son 7 günde +${fmtNum(s.users_7d)}</div></div>
    <div class="stat"><div class="k">Misafir soruları</div><div class="v">%${fmtNum(s.guest_share)}</div><div class="s">tüm sorular içinde</div></div>
    <div class="stat"><div class="k">Doğrulama başarısı</div><div class="v">${okRate === null ? '—' : '%' + okRate}</div><div class="s">dokümana dayalı cevaplarda</div></div>
    <div class="stat"><div class="k">Doküman</div><div class="v">${fmtNum(s.docs)}</div><div class="s">${fmtNum(s.chunks)} parça · ${fmtNum(s.tokens)} token</div></div>
    <div class="stat"><div class="k">Acil durum algılanan</div><div class="v">${fmtNum(s.emergency)}</div><div class="s">112 yönlendirmesi yapıldı</div></div>
  </div>
  <div class="grid-2">
    <section class="card block" aria-labelledby="dailyT"><h2 id="dailyT">Günlük soru sayısı (son 14 gün)</h2>
      <div class="chart" role="img" aria-label="Son 14 günde günlük soru sayısı. Ayrıntılar aşağıdaki tabloda.">
        ${s.daily.map(d => `<div class="bar-col"><button type="button" aria-label="${esc(d.day)}: ${fmtNum(d.count)} soru"><span class="bar${d.count ? '' : ' zero'}" data-h="${d.count ? Math.max(3, d.count / max * 100).toFixed(1) : '1.5'}"></span></button><span class="tip" aria-hidden="true">${esc(d.day)} · ${fmtNum(d.count)} soru</span></div>`).join('')}
      </div>
      <div class="axis" aria-hidden="true">${s.daily.map(d => `<span>${esc(d.day)}</span>`).join('')}</div>
      <details class="table-view"><summary>Tablo olarak göster</summary>
        <table class="data"><thead><tr><th scope="col">Gün</th><th scope="col" class="num">Soru</th></tr></thead>
        <tbody>${s.daily.map(d => `<tr><td>${esc(d.day)}</td><td class="num">${fmtNum(d.count)}</td></tr>`).join('')}</tbody></table></details>
    </section>
    <section class="card block" aria-labelledby="modeT"><h2 id="modeT">Cevap kaynağı</h2>${breakdown(s.modes, MODE_NAMES)}
      <h2 class="sub-head">Doğrulama sonucu</h2>${breakdown(s.verify, VERIFY_NAMES)}</section>
  </div>
  <section class="block" aria-labelledby="useT"><h2 id="useT">Doküman kullanımı</h2>
    <div class="table-wrap"><table class="data"><thead><tr><th scope="col">Doküman</th><th scope="col" class="num">Cevaplarda kullanıldı</th><th scope="col">Son kullanım</th></tr></thead>
    <tbody>${s.doc_usage.length ? s.doc_usage.map(d => `<tr><td>${esc(d.name)}</td><td class="num">${fmtNum(d.count)}</td><td>${esc(d.last || '—')}</td></tr>`).join('')
      : '<tr><td colspan="3">Henüz doküman yok.</td></tr>'}</tbody></table></div>
    <p class="hint mt-sm">Hiç kullanılmayan dokümanlar, soruların o konulara gelmediğini ya da dokümanın okunamadığını gösterebilir.</p></section>`;
  main.querySelectorAll('[data-w]').forEach(el => { el.style.width = el.dataset.w + '%'; });
  main.querySelectorAll('[data-h]').forEach(el => { el.style.height = el.dataset.h + '%'; });
}

/* ---------- Dokümanlar ---------- */
let formats = [];
async function pageDocs(main) {
  main.innerHTML = `<div class="page-head"><div><h1>Dokümanlar</h1><p>Asistanın cevaplarına kaynak olan kurum dokümanları. Kullanıcılar yalnızca adlarını görür.</p></div>
    <div class="tools"><button class="btn btn-ghost" id="scanBtn">${I('redo', 'icon-sm')}Klasörü tara</button>
    <button class="btn btn-ghost" id="fullBtn">Tümünü yeniden indeksle</button></div></div>
    <label class="drop" id="drop"><input type="file" id="fileIn" multiple class="sr-only">${I('upload')}
      <b>Dosyaları buraya sürükleyin ya da seçin</b><small>PDF, Word, Excel, PowerPoint, CSV, HTML, TXT, MD, RTF, ODT · eklenince otomatik okunur</small></label>
    <div id="progress" class="progress" hidden aria-live="polite"><span id="progText"></span><div class="track"><i id="progBar"></i></div></div>
    <div class="table-wrap"><table class="data"><caption class="sr-only">Doküman listesi</caption>
      <thead><tr><th scope="col">Doküman</th><th scope="col" class="num">Sayfa</th><th scope="col" class="num">Parça</th><th scope="col" class="num">Token</th><th scope="col" class="num">Boyut</th><th scope="col">Eklenme</th><th scope="col"><span class="sr-only">İşlemler</span></th></tr></thead>
      <tbody id="docRows"></tbody></table></div>`;
  $('fileIn').addEventListener('change', e => { upload([...e.target.files]); e.target.value = ''; });
  const drop = $('drop');
  ['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(t => drop.addEventListener(t, () => drop.classList.remove('over')));
  drop.addEventListener('drop', e => { e.preventDefault(); upload([...e.dataTransfer.files]); });
  $('scanBtn').addEventListener('click', async () => applyStatus(await api('/api/admin/reindex', { method: 'POST', body: {} })));
  $('fullBtn').addEventListener('click', async () => {
    if (await confirmBox('Tüm dokümanlar baştan okunup vektörlenecek. Büyük doküman setlerinde bu uzun sürebilir.', 'Yeniden indeksle'))
      applyStatus(await api('/api/admin/reindex', { method: 'POST', body: { force: true } }));
  });
  $('docRows').addEventListener('click', onDocAction);
  applyStatus(await api('/api/admin/status'));
}
function applyStatus(d) {
  if (!$('docRows')) return;
  formats = d.formats || formats;
  $('fileIn').accept = formats.join(',');
  $('docRows').innerHTML = d.docs.length ? d.docs.map(x => `<tr>
    <td><div class="name-cell"><span class="type">${esc(x.type)}</span><span><span class="n">${esc(x.name)}</span>${x.warning ? `<span class="warn-text">${I('warn', 'icon-sm')} ${esc(x.warning)}</span>` : ''}</span></div></td>
    <td class="num">${x.pages ? fmtNum(x.pages) : '—'}</td><td class="num">${fmtNum(x.chunks)}</td><td class="num">${fmtNum(x.tokens)}</td><td class="num">${fmtSize(x.size)}</td><td>${fmtDate(x.added)}</td>
    <td><div class="row-actions">
      ${x.chunks ? `<button class="btn btn-ghost" data-view="${esc(x.name)}">İçeriği gör</button>` : ''}
      <a class="btn btn-ghost" href="/api/admin/file?name=${esc(encodeURIComponent(x.name))}" download>İndir</a>
      <button class="btn btn-ghost" data-del="${esc(x.name)}" aria-label="${esc(x.name)} dokümanını sil">Sil</button></div></td></tr>`).join('')
    : '<tr><td colspan="7">Henüz doküman yok. Yukarıdaki alandan ekleyin.</td></tr>';
  const ix = d.indexing, box = $('progress');
  if (ix && ix.running) {
    box.hidden = false;
    const m = /(\d+)\/(\d+)/.exec(ix.step || ''), part = m ? +m[1] / +m[2] : 0;
    $('progText').textContent = ix.file ? `Okunuyor (${ix.done + 1}/${ix.total}): ${ix.file}${ix.step ? ' · ' + ix.step : ''}` : 'Dokümanlar kontrol ediliyor…';
    $('progBar').style.width = (ix.total ? Math.min(100, (ix.done + part) / ix.total * 100) : 4) + '%';
    if (!pollT) pollT = setInterval(async () => {
      try {
        const s = await api('/api/admin/status'); applyStatus(s);
        if (!s.indexing.running) { clearInterval(pollT); pollT = null; toast('Dokümanlar kullanıma hazır'); announce('İndeksleme tamamlandı'); }
      } catch { clearInterval(pollT); pollT = null; }
    }, 1200);
  } else box.hidden = true;
}
async function upload(files) {
  for (const f of files) {
    const ext = '.' + (f.name.split('.').pop() || '').toLowerCase();
    if (formats.length && !formats.includes(ext)) { toast(`${f.name}: desteklenmeyen dosya türü`, true); continue; }
    $('progress').hidden = false; $('progText').textContent = `Yükleniyor: ${f.name}`; $('progBar').style.width = '0';
    try { applyStatus(await api('/api/admin/upload?name=' + encodeURIComponent(f.name), { method: 'POST', raw: f })); announce(`${f.name} yüklendi`); }
    catch (err) { toast(`${f.name}: ${err.message}`, true); }
  }
}
async function onDocAction(e) {
  const v = e.target.closest('[data-view]'), d = e.target.closest('[data-del]');
  if (v) openDoc(v.dataset.view);
  if (d && await confirmBox(`“${d.dataset.del}” kalıcı olarak silinecek ve asistan artık bu dokümanı kullanmayacak.`)) {
    try { applyStatus(await api('/api/admin/delete', { method: 'POST', body: { name: d.dataset.del } })); toast('Doküman silindi'); }
    catch (err) { toast(err.message, true); }
  }
}
let chunkData = [];
async function openDoc(name) {
  const d = await api('/api/admin/doc?name=' + encodeURIComponent(name));
  chunkData = d.chunks;
  $('docDlgTitle').textContent = name;
  $('docDlgSub').textContent = `${d.chunks.length} parça · ${fmtNum(d.chunks.reduce((a, c) => a + (c.tokens || 0), 0))} token. Asistan bu parçaları kaynak olarak kullanır.`;
  $('chunkSearch').value = ''; renderChunks('');
  $('docDlg').showModal();
}
function renderChunks(term) {
  const t = term.trim().toLocaleLowerCase('tr');
  const list = chunkData.map((c, i) => [c, i]).filter(([c]) => !t || c.text.toLocaleLowerCase('tr').includes(t));
  const hl = (s) => {
    const raw = String(s ?? '');
    if (!t) return esc(raw);
    const re = new RegExp(t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
    let out = '', last = 0, m;
    while ((m = re.exec(raw)) !== null) {
      out += esc(raw.slice(last, m.index)) + `<mark>${esc(m[0])}</mark>`;
      last = m.index + m[0].length;
      if (!m[0].length) break;
    }
    return out + esc(raw.slice(last));
  };
  $('chunks').innerHTML = list.length ? list.slice(0, 300).map(([c, i]) => `<article class="chunk"><header><span>Parça ${i + 1}</span>${c.loc ? `<span>· ${esc(c.loc)}</span>` : ''}<span>· ${c.tokens ? fmtNum(c.tokens) : '?'} token</span></header><pre>${hl(c.text)}</pre></article>`).join('')
    : '<p class="hint">Eşleşen parça yok.</p>';
}
$('chunkSearch').addEventListener('input', e => renderChunks(e.target.value));

/* ---------- Kullanıcılar ---------- */
async function pageUsers(main) {
  const d = await api('/api/admin/users');
  main.innerHTML = `<div class="page-head"><div><h1>Kullanıcılar</h1><p>E-posta ya da Google ile kayıt olan kullanıcılar. Misafirler burada görünmez.</p></div></div>
    <div class="table-wrap"><table class="data"><caption class="sr-only">Kullanıcı listesi</caption>
    <thead><tr><th scope="col">Kullanıcı</th><th scope="col">Giriş yöntemi</th><th scope="col">Kayıt</th><th scope="col">Son giriş</th><th scope="col" class="num">Soru</th><th scope="col">Durum</th><th scope="col"><span class="sr-only">İşlemler</span></th></tr></thead>
    <tbody id="userRows"></tbody></table></div>`;
  renderUsers(d.users);
  $('userRows').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-act]'); if (!b) return;
    const { act, id, email } = b.dataset;
    if (act === 'delete' && !await confirmBox(`${email} hesabı kalıcı olarak silinecek.`)) return;
    try { renderUsers((await api('/api/admin/user', { method: 'POST', body: { id: +id, action: act } })).users); toast('Güncellendi'); }
    catch (err) { toast(err.message, true); }
  });
}
function renderUsers(users) {
  $('userRows').innerHTML = users.length ? users.map(u => `<tr>
    <td><strong>${esc(u.name)}</strong><br><span class="hint">${esc(u.email)}</span></td>
    <td>${u.google ? 'Google' : 'E-posta kodu'}</td><td>${esc(u.created)}</td><td>${esc(u.last_login || '—')}</td><td class="num">${fmtNum(u.chats)}</td>
    <td>${u.disabled ? '<span class="badge badge-danger">Devre dışı</span>' : '<span class="badge badge-ok">Etkin</span>'}</td>
    <td><div class="row-actions"><button class="btn btn-ghost" data-act="${u.disabled ? 'enable' : 'disable'}" data-id="${esc(u.id)}" data-email="${esc(u.email)}">${u.disabled ? 'Etkinleştir' : 'Devre dışı bırak'}</button>
      <button class="btn btn-ghost" data-act="delete" data-id="${esc(u.id)}" data-email="${esc(u.email)}" aria-label="${esc(u.email)} hesabını sil">Sil</button></div></td></tr>`).join('')
    : '<tr><td colspan="7">Henüz kayıtlı kullanıcı yok.</td></tr>';
}

/* ---------- Ayarlar ---------- */
const F = {
  num: (k, label, s, step, hint) => `<div class="field"><label for="f_${k}">${label}</label><input class="input" id="f_${k}" data-k="${k}" data-type="num" type="number" step="${step}" value="${esc(s[k])}"${hint ? ` aria-describedby="h_${k}"` : ''}>${hint ? `<p class="hint" id="h_${k}">${hint}</p>` : ''}</div>`,
  text: (k, label, s, hint, type = 'text', ph = '') => `<div class="field"><label for="f_${k}">${label}</label><input class="input" id="f_${k}" data-k="${k}" type="${type}" value="${esc(s[k])}" placeholder="${esc(ph)}" autocomplete="off"${hint ? ` aria-describedby="h_${k}"` : ''}>${hint ? `<p class="hint" id="h_${k}">${hint}</p>` : ''}</div>`,
  bool: (k, label, s, hint) => `<label class="check"><input type="checkbox" data-k="${k}" data-type="bool"${s[k] ? ' checked' : ''}><span>${label}${hint ? `<small>${hint}</small>` : ''}</span></label>`,
};
async function pageSettings(main) {
  const d = await api('/api/admin/settings'); const s = d.settings;
  const models = d.models.map(m => `<option value="${esc(m.name)}"${m.name === s.chat_model ? ' selected' : ''}>${esc(m.name)}${m.params ? ' (' + esc(m.params) + ')' : ''}</option>`).join('');
  main.innerHTML = `<div class="page-head"><div><h1>Ayarlar</h1><p>Değişiklikler kaydedildiği anda geçerli olur.</p></div></div>
  <div class="settings">
  <form class="card" data-section="model"><h2>Model ve doğruluk</h2><p>Halüsinasyonu en aza indirmek için cevaplar kaynaklarla otomatik karşılaştırılır.</p>
    <div class="field"><label for="f_chat_model">Cevap modeli</label><select class="input" id="f_chat_model" data-k="chat_model">${models || `<option>${esc(s.chat_model)}</option>`}</select>
      <p class="hint">${d.vision ? 'Bu model fotoğraf okuyabilir.' : 'Bu model fotoğraf okuyamaz; fotoğraflı sorular aşağıdaki fotoğraf modeline gider.'}${d.token_ratio ? ` Türkçe metinde bge-m3'e göre ${esc(String(d.token_ratio).replace('.', ','))} kat token harcar (ölçüldü).` : ''}${d.ctx && d.ctx.trained && d.ctx.effective < s.num_ctx ? ` Model ${fmtNum(d.ctx.trained)} token bağlamla eğitildiği için bağlam ${fmtNum(d.ctx.effective)} ile sınırlanır.` : ''}</p></div>
    ${d.vision ? '' : `<div class="field"><label for="f_vision_model">Fotoğraf modeli</label><select class="input" id="f_vision_model" data-k="vision_model">
      <option value=""${s.vision_model ? '' : ' selected'}>Yok (fotoğraf ekleri kapalı)</option>${(d.vision_models || []).map(n => `<option value="${esc(n)}"${n === s.vision_model ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select>
      <p class="hint">Fotoğraf eklenen sorular bu modelle cevaplanır; diğer sorular cevap modeliyle.</p></div>`}
    ${F.bool('strict_mode', 'Katı mod: yalnızca dokümanlardan cevap ver', s, 'Açıkken dokümanda olmayan sorulara genel bilgiyle cevap verilmez; “dokümanlarda bilgi yok” denir. Yanlış bilgi riski en düşük ayar.')}
    ${F.bool('verify_answers', 'Cevapları model ile doğrula', s, 'Kod ile yapılan kaynak ve sayı kontrolüne ek olarak, model cevabı kaynaklarla karşılaştırır. Cevap başına 10-30 sn ekler.')}
    <div class="form-grid">
      ${F.num('temperature', 'Sıcaklık', s, '0.05', 'Düşük = daha tutarlı ve temkinli. Sağlık için 0–0,2 önerilir.')}
      ${F.num('top_k', 'Kaynak parça sayısı', s, '1', 'Her soruda modele verilen en fazla parça.')}
      ${F.num('min_score', 'Alaka eşiği', s, '0.01', 'Bu benzerliğin altındaki parçalar kullanılmaz.')}
      ${F.num('rel_margin', 'En iyi sonuca uzaklık', s, '0.01', 'En iyi parçadan bu kadar zayıf olanlar elenir.')}
    </div>
    <div class="card-foot"><button class="btn btn-primary" type="submit">Kaydet</button></div></form>

  <form class="card" data-section="token"><h2>Tokenizasyon ve bağlam</h2>
    <p>Parçalar karakterle değil token ile ölçülür (bge-m3 tokenizer'ı${d.tokenizer ? ', yüklü' : ' <strong>yüklü değil: tahmini sayım kullanılıyor</strong>'}). Parça ayarı değişirse dokümanlar yeniden indekslenir.</p>
    <div class="form-grid">
      ${F.num('chunk_tokens', 'Parça boyutu (token)', s, '10', 'Önerilen: 250–400.')}
      ${F.num('chunk_overlap_tokens', 'Parça örtüşmesi (token)', s, '10', 'Bağlamın kopmaması için ardışık parçalar bu kadar örtüşür.')}
      ${F.num('num_ctx', 'Bağlam penceresi (token)', s, '1024', 'Modelin tek seferde okuduğu toplam token. Artırmak bellek kullanımını artırır.')}
      ${F.num('answer_tokens', 'En uzun cevap (token)', s, '100', '')}
      ${F.num('attachment_tokens', 'Eklenen dosyadan okunacak (token)', s, '100', 'Kullanıcının eklediği uzun belgeler bu sınırda kesilir.')}
    </div>
    <div class="card-foot"><button class="btn btn-primary" type="submit">Kaydet</button></div></form>

  <form class="card" data-section="access"><h2>Erişim</h2><p>Kimlerin sohbet edebileceği ve giriş bildirimleri.</p>
    ${F.bool('guest_enabled', 'Misafir girişine izin ver', s, 'Kapalıysa sohbet için giriş zorunludur.')}
    ${F.bool('guest_attachments', 'Misafirler dosya ve fotoğraf ekleyebilsin', s, 'Önerilmez: kötüye kullanıma açıktır.')}
    ${F.bool('login_notify', 'Her girişte kullanıcıya bildirim e-postası gönder', s, "ChatGPT'deki gibi “Hesabınıza yeni giriş yapıldı” e-postası.")}
    ${F.text('public_url', 'Sitenin genel adresi', s, 'Google girişinin geri dönüş adresi ve e-postalardaki bağlantılar için. Örnek: https://saglik.ornek.com', 'url')}
    <div class="card-foot"><button class="btn btn-primary" type="submit">Kaydet</button></div></form>

  <form class="card" data-section="mail"><h2>E-posta (Gmail, ücretsiz)</h2>
    <p>Giriş kodları ve giriş bildirimleri bu hesaptan gönderilir. Gmail günde 500 e-postaya kadar ücretsizdir. Durum: ${d.smtp_ok ? '<span class="badge badge-ok">Ayarlı</span>' : '<span class="badge badge-warn">Ayarlanmadı</span>'}</p>
    <ol class="steps"><li>Gönderici Gmail hesabında <strong>2 Adımlı Doğrulama</strong>'yı açın.</li>
      <li><a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener noreferrer">myaccount.google.com/apppasswords</a> adresinde “Halk Sağlığı” adıyla bir <strong>uygulama şifresi</strong> oluşturun.</li>
      <li>16 karakterlik şifreyi aşağıya girin ve kaydedin, ardından deneme e-postası gönderin.</li></ol>
    <div class="form-grid">
      ${F.text('smtp_user', 'Gmail adresi', s, '', 'email', 'ornek@gmail.com')}
      ${F.text('smtp_password', 'Uygulama şifresi', s, s.smtp_password_set ? 'Kayıtlı. Değiştirmek için yenisini yazın.' : '', 'password', s.smtp_password_set ? '•••• •••• •••• ••••' : 'abcd efgh ijkl mnop')}
      ${F.text('smtp_from_name', 'Gönderen adı', s)}
      ${F.text('smtp_host', 'SMTP sunucusu', s)}
      ${F.num('smtp_port', 'Port', s, '1', '465 (SSL) önerilir.')}
    </div>
    <div class="card-foot"><input class="input test-mail-in" id="testTo" type="email" placeholder="Deneme alıcısı" aria-label="Deneme e-postası alıcısı">
      <button class="btn btn-ghost" type="button" id="testMail">Deneme e-postası gönder</button><button class="btn btn-primary" type="submit">Kaydet</button></div></form>

  <form class="card" data-section="google"><h2>Google ile giriş (ücretsiz)</h2>
    <p>Durum: ${d.google_ok ? '<span class="badge badge-ok">Ayarlı</span>' : '<span class="badge badge-warn">Ayarlanmadı</span>'}</p>
    <ol class="steps"><li><a href="https://console.cloud.google.com/apis/credentials" target="_blank" rel="noopener noreferrer">Google Cloud Console › Kimlik bilgileri</a>'nde yeni bir proje açın.</li>
      <li>“OAuth izin ekranı”nı <strong>Harici</strong> olarak yapılandırın (uygulama adı, destek e-postası).</li>
      <li>“Kimlik bilgisi oluştur › OAuth istemci kimliği › Web uygulaması” seçin.</li>
      <li>“Yetkili yönlendirme URI'leri”ne aşağıdaki adresi ekleyin.</li>
      <li>Verilen İstemci kimliği ve İstemci gizli anahtarını buraya girin.</li></ol>
    <div class="field"><label for="redir">Yönlendirme URI'si</label><div class="copy-row"><input class="input" id="redir" readonly value="${esc(d.google_redirect)}">
      <button class="btn btn-ghost" type="button" id="copyRedir">Kopyala</button></div>
      <p class="hint">“Sitenin genel adresi” değişirse bu adres de değişir.</p></div>
    <div class="form-grid">
      ${F.text('google_client_id', 'İstemci kimliği (Client ID)', s, '', 'text', '…apps.googleusercontent.com')}
      ${F.text('google_client_secret', 'İstemci gizli anahtarı', s, s.google_client_secret_set ? 'Kayıtlı. Değiştirmek için yenisini yazın.' : '', 'password')}
    </div>
    <div class="card-foot"><button class="btn btn-primary" type="submit">Kaydet</button></div></form>
  </div>`;
  main.querySelectorAll('form[data-section]').forEach(f => f.addEventListener('submit', async (e) => {
    e.preventDefault(); const body = {};
    f.querySelectorAll('[data-k]').forEach(el => {
      const k = el.dataset.k;
      if (el.dataset.type === 'bool') body[k] = el.checked;
      else if (el.dataset.type === 'num') body[k] = el.value === '' ? null : Number(el.value);
      else body[k] = el.value;
    });
    const btn = f.querySelector('[type=submit]'); btn.disabled = true;
    try { await api('/api/admin/settings', { method: 'POST', body }); toast('Ayarlar kaydedildi'); await pageSettings(main); }
    catch (err) { toast(err.message, true); btn.disabled = false; }
  }));
  $('testMail').addEventListener('click', async () => {
    const to = $('testTo').value.trim(); if (!to) { $('testTo').focus(); toast('Alıcı adresi girin', true); return; }
    try { await api('/api/admin/test-mail', { method: 'POST', body: { to } }); toast('Deneme e-postası gönderildi'); }
    catch (err) { toast(err.message, true); }
  });
  $('copyRedir').addEventListener('click', () => navigator.clipboard.writeText($('redir').value).then(() => toast('Kopyalandı')));
}

/* ---------- Hesap ---------- */
async function pageAccount(main) {
  main.innerHTML = `<div class="page-head"><div><h1>Hesap</h1><p>Yönetici şifresini değiştirin. Diğer cihazlardaki oturumlar kapatılır.</p></div></div>
    <div class="card narrow-card">${passwordForm(false)}</div>
    <div class="alert alert-info narrow-card mt-md">${I('info')}<span>Şifreyi unutursanız sunucunun bulunduğu bilgisayarda <code>python3 app.py --admin-sifre-sifirla</code> komutunu çalıştırın.</span></div>`;
  bindPasswordForm(() => pageAccount(main));
}

/* ---------- Başlat ---------- */
async function boot() {
  let me;
  try {
    const r = await fetch('/api/me');
    if (!r.ok) throw new Error('HTTP ' + r.status);
    me = await r.json();
  } catch { renderLogin('Sunucuya ulaşılamadı'); return; }
  if (!me.user || me.user.role !== 'admin') { renderLogin(); return; }
  if (me.user.must_change) { renderChangePassword(true); return; }
  renderShell(); route();
}
boot();
