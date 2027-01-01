/* Halk Sağlığı Asistanı: sohbet sayfası */
'use strict';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const ICONS = {
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  warn: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0zM12 9v4M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  redo: '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/><path d="M21 3v5h-5"/>',
  trash: '<path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>',
  up: '<path d="M12 19V5M5 12l7-7 7 7"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  phone: '<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1.9.4 1.8.7 2.7a2 2 0 0 1-.5 2.1L8 9.8a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.7.7a2 2 0 0 1 1.7 2z"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  spinner: '<path d="M21 12a9 9 0 1 1-6.2-8.6"/>',
  mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
  panel: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>',
};
const I = (name, cls = 'icon', extra = '') =>
  `<svg class="${cls} ${extra}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg>`;
const GOOGLE = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.3-2.1 3.5-5.2 3.5-8.8z"/><path fill="#34A853" d="M12 24c3.2 0 6-1.1 7.9-2.9l-3.9-3c-1 .7-2.4 1.1-4 1.1-3.1 0-5.7-2.1-6.7-4.9h-4v3.1A12 12 0 0 0 12 24z"/><path fill="#FBBC05" d="M5.3 14.3a7.2 7.2 0 0 1 0-4.6V6.6h-4a12 12 0 0 0 0 10.8z"/><path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.3 6.6l4 3.1C6.3 6.9 8.9 4.8 12 4.8z"/></svg>';

/* ---------- Sunucu ---------- */
async function api(path, { method = 'GET', body, raw } = {}) {
  const opts = { method, headers: {} };
  if (method !== 'GET') opts.headers['X-HS'] = '1';
  if (raw !== undefined) opts.body = raw;
  else if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  const r = await fetch(path, opts);
  let data = {};
  try { data = await r.json(); } catch { /* boş */ }
  if (!r.ok) { const e = new Error(data.error || 'İstek başarısız'); e.status = r.status; e.data = data; throw e; }
  return data;
}

/* ---------- Durum ---------- */
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* dolu */ } },
};
let me = { user: null, features: {}, attach_types: [] };
let chats = [], currentId = null, busy = false, controller = null, timer = null;
let pending = []; // eklenecek dosyalar: {key, id?, name, kind, loading}
const isAdminUser = () => Boolean(me.user && me.user.role === 'admin' && !me.user.must_change);
const isAnyAdmin = () => Boolean(me.user && me.user.role === 'admin');
const chatKey = () => 'hs.chats.' + (me.user ? me.user.email : 'misafir');
// Bellekteki sohbetlerin sahibi. Kimlik değişip liste yenilenmeden yapılan kayıt başka hesaba yazamaz.
let chatsOwner = null, storeBlocked = false, unreadable = [], sessionEpoch = 0;
const fromStore = new WeakSet(); // daha önce kaydedilmiş iletiler: silinmez, değiştirilmez
// İzin listesi: yalnızca sunucunun herkese açık işaretlediği yanıt diske yazılır. Yönetici yanıtı,
// işaretsiz veya yarım kalan yanıt içeriksiz bir yer tutucuya dönüşür.
const storable = (m) => m.role === 'user' || fromStore.has(m) || m.audience === 'public-v1' ? m
  : { role: 'assistant', audience: 'withheld', content: '' };
const save = () => {
  if (isAnyAdmin() || storeBlocked || chatsOwner !== chatKey()) return;
  store.set(chatKey(), [...chats.slice(0, 100).map(c => ({ ...c, messages: c.messages.map(storable) })), ...unreadable]);
};
const validChat = (c) => Boolean(c && typeof c === 'object' && typeof c.id === 'string' && Array.isArray(c.messages) &&
  c.messages.every(m => m && typeof m === 'object' && (m.content === undefined || typeof m.content === 'string')) &&
  (c.title === undefined || typeof c.title === 'string'));
const current = () => chats.find(c => c.id === currentId);
const loadChats = () => {
  // Mevcut localStorage kayıtlarını otomatik silme/değiştirme; yönetici oturumu yalnız bellekte kalır.
  if (busy) stop();
  sessionEpoch++; // uçuştaki yanıt artık bu oturuma ait değildir
  chatsOwner = chatKey(); storeBlocked = false; unreadable = []; chats = []; currentId = null;
  if (!isAnyAdmin()) {
    let raw = null;
    try { const v = localStorage.getItem(chatKey()); raw = v ? JSON.parse(v) : []; } catch { /* okunamadı */ }
    if (Array.isArray(raw)) {
      chats = raw.filter(validChat); unreadable = raw.filter(c => !validChat(c));
      for (const c of chats) for (const m of c.messages) fromStore.add(m);
    } else {
      // Okunamayan kaydın üzerine yazma; bu oturumda sohbetler yalnız bellekte kalır.
      storeBlocked = true;
      toast('Eski sohbet kaydı okunamadı. Kayıt korunuyor; yeni sohbetler saklanmayacak.', true);
    }
  }
  setFilters({});
};
const HIDDEN_LEGACY_MSG = 'Bu yanıt gizlilik nedeniyle gösterilmiyor.';
const canRenderAssistant = (m) => !m || m.role !== 'assistant' || isAdminUser() || m.audience === 'public-v1';

/* ---------- Tema: yalnızca açık / koyu ---------- */
const darkMQ = matchMedia('(prefers-color-scheme: dark)');
const reduceMQ = matchMedia('(prefers-reduced-motion: reduce)');
let prefs = store.get('hs.prefs', {});
const effectiveTheme = () => prefs.theme === 'light' || prefs.theme === 'dark' ? prefs.theme : (darkMQ.matches ? 'dark' : 'light');
function applyTheme() {
  const t = effectiveTheme(), b = $('themeBtn'), label = t === 'dark' ? 'Açık temaya geç' : 'Koyu temaya geç';
  document.documentElement.dataset.theme = t;
  b.innerHTML = I(t === 'dark' ? 'sun' : 'moon'); b.setAttribute('aria-label', label); b.title = label;
}
$('themeBtn').addEventListener('click', () => { prefs = { theme: effectiveTheme() === 'dark' ? 'light' : 'dark' }; store.set('hs.prefs', prefs); applyTheme(); });
darkMQ.addEventListener('change', () => { if (!prefs.theme || prefs.theme === 'auto') applyTheme(); });

/* ---------- Markdown (önce kaçış, sonra biçim: XSS'e karşı güvenli) ---------- */
// [Kaynak: ...] etiketleri, alttaki numaralı kaynak listesine bağlanan dipnotlara dönüşür
let CITE = { list: [], id: 'x' };
function citeRef(label) {
  const n = CITE.list.findIndex(s => label === esc(s.name));
  if (n < 0) return '';
  return `<sup class="fn"><a href="#ref-${CITE.id}-${n + 1}" aria-label="Kaynak ${n + 1}: ${esc(CITE.list[n].name)}">${n + 1}</a></sup>`;
}
const ANY_CITE_RE = /\s*\[\s*kaynak(?:\s*[^\]:\[]{0,20})?:\s*([^\]]*)\]/gi;
const STRICT_CITE_RE = /^\s*\[Kaynak:\s*([^\]\r\n]*)\]$/i;
const UNCLOSED_CITE_RE = /\s*\[\s*kaynak(?:\s*[^\]:\[]{0,20})?:[^\]]*$/i;
function inline(s) {
  const cites = [];
  let out = esc(s).replace(/\u0000/g, '').replace(ANY_CITE_RE, (full, l) => {
    cites.push(STRICT_CITE_RE.test(full) ? citeRef(l.trim()) : '');
    return `\u0000CITE${cites.length - 1}\u0000`;
  }).replace(UNCLOSED_CITE_RE, '');
  return out
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>')
    .replace(/^Genel bilgi olarak:/i, '<span class="general-sep">Genel bilgi olarak:</span>')
    .replace(/\u0000CITE(\d+)\u0000/g, (_, idx) => cites[+idx] || '');
}
const EMERGENCY_RE = /^bu bir acil durum olabilir/i;
// Acil durum bandı: türü sunucu belirler (acil | zehir | ruh)
let EMK = 'acil';
const EMERGENCY_TEXT = {
  acil: "Bu bir acil durum olabilir: hemen 112'yi arayın.",
  zehir: "Zehirlenme şüphesi: hemen 112'yi arayın. Ulusal Zehir Danışma Merkezi 114'tür.",
  ruh: "Yalnız değilsiniz. Kendinizi ya da bir başkasını tehlikede hissediyorsanız hemen 112'yi arayın.",
};
const emergencyHTML = (text) => {
  const kind = EMERGENCY_TEXT[EMK] ? EMK : 'acil';
  const call = (n, label) => `<a href="tel:${n}">${I('phone', 'icon-sm')}${label}</a>`;
  return `<div class="emergency${kind === 'ruh' ? ' support' : ''}" role="alert">${I(kind === 'ruh' ? 'info' : 'warn')}<span>${esc(kind === 'acil' && text ? text : EMERGENCY_TEXT[kind])}</span>
  <span class="calls">${call(112, "112'yi ara")}${kind === 'zehir' ? call(114, "114 Zehir Danışma") : ''}</span></div>`;
};
function md(src) {
  const lines = String(src).replace(/\r/g, '').split('\n');
  let h = '', list = null, para = [], tbl = [];
  const fp = () => { if (para.length) { h += '<p>' + inline(para.join(' ')) + '</p>'; para = []; } };
  const fl = () => { if (list) { h += `</${list}>`; list = null; } };
  const ft = () => {
    if (!tbl.length) return;
    const rows = tbl.filter(r => !/^\|?\s*:?-{2,}/.test(r)).map(r => r.replace(/^\||\|$/g, '').split('|').map(c => c.trim()));
    h += '<div class="tbl"><table>' + rows.map((r, i) => '<tr>' + r.map(c => i ? `<td>${inline(c)}</td>` : `<th scope="col">${inline(c)}</th>`).join('') + '</tr>').join('') + '</table></div>';
    tbl = [];
  };
  for (const raw of lines) {
    const line = raw.trimEnd(), t = line.trim(); let m;
    if (t.startsWith('|') && t.length > 2) { fp(); fl(); tbl.push(t); continue; } else ft();
    if (!t) { fp(); fl(); continue; }
    if (/^(\*\*\*|---|___)\s*$/.test(t)) { fp(); fl(); h += '<hr>'; continue; }
    if ((m = t.match(/^(#{1,4})\s+(.*)$/))) { fp(); fl(); h += `<h4>${inline(m[2])}</h4>`; continue; }
    if (EMERGENCY_RE.test(t.replace(/\*/g, ''))) { fp(); fl(); h += emergencyHTML(t.replace(/\*\*/g, '')); continue; }
    if ((m = line.match(/^\s*[-*•]\s+(.*)$/))) { fp(); if (list !== 'ul') { fl(); h += '<ul>'; list = 'ul'; } h += `<li>${inline(m[1])}</li>`; continue; }
    if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { fp(); if (list !== 'ol') { fl(); h += '<ol>'; list = 'ol'; } h += `<li>${inline(m[1])}</li>`; continue; }
    if (list) fl();
    para.push(t);
  }
  ft(); fp(); fl();
  return h;
}
const withCaret = (html) => html.replace(/(<\/(?:p|li|h4|td)>)((?:<\/(?:ul|ol|tr|table|div)>)*)$/, '<span class="caret" aria-hidden="true"></span>$1$2') || '<span class="caret" aria-hidden="true"></span>';

/* ---------- Kenar menüsü: geçmiş ---------- */
function renderHistory() {
  const term = $('search').value.trim().toLocaleLowerCase('tr');
  const list = chats.filter(c => !term || (c.title || '').toLocaleLowerCase('tr').includes(term) ||
    c.messages.some(m => canRenderAssistant(m) && (m.content || '').toLocaleLowerCase('tr').includes(term)));
  if (!list.length) { $('history').innerHTML = `<p class="empty">${term ? 'Eşleşen sohbet yok' : 'Sohbetleriniz burada görünecek'}</p>`; return; }
  const today = new Date().setHours(0, 0, 0, 0), week = today - 6 * 864e5;
  const groups = [['Bugün', c => c.updated >= today], ['Son 7 gün', c => c.updated < today && c.updated >= week], ['Daha eski', c => c.updated < week]];
  $('history').innerHTML = groups.map(([name, f]) => {
    const g = list.filter(f); if (!g.length) return '';
    return `<h2>${name}</h2><ul>` + g.map(c => `<li class="chat-item${c.id === currentId ? ' active' : ''}">
      <button class="open" data-id="${esc(c.id)}"${c.id === currentId ? ' aria-current="page"' : ''}>${esc(c.title)}</button>
      <button class="icon-btn del" data-del="${esc(c.id)}" aria-label="“${esc(c.title)}” sohbetini sil">${I('trash', 'icon-sm')}</button></li>`).join('') + '</ul>';
  }).join('');
}
$('history').addEventListener('click', (e) => {
  const del = e.target.closest('[data-del]');
  if (del) {
    const id = del.dataset.del; chats = chats.filter(c => c.id !== id); save();
    if (id === currentId) newChat(); else renderHistory();
    toast(storeBlocked ? 'Kayıt okunamadığı için yalnızca bu görünümden silindi' : 'Sohbet silindi', storeBlocked); $('search').focus(); return;
  }
  const it = e.target.closest('[data-id]'); if (!it) return;
  if (busy) stop();
  currentId = it.dataset.id;
  const last = current().messages.filter(m => m.role === 'user').pop();
  setFilters(last?.filters || {});
  renderThread(); renderHistory(); closeSide(); $('q').focus();
});
$('search').addEventListener('input', renderHistory);

/* ---------- Sohbet görünümü ---------- */
const SUGGEST = [
  ['Aşılama', 'Çocukluk dönemi aşı takvimi nasıldır?'],
  ['Taramalar', 'Kanser taramaları hangi yaşlarda yapılır?'],
  ['Bulaşıcı hastalıklar', 'Kuduz riskli temasta ne yapılmalı?'],
  ['Beslenme', 'Sağlıklı bir yetişkin günde ne kadar tuz tüketmeli?'],
];
let docTotal = null;   // yüklü doküman sayısı (loadDocs doldurur)
function greeting(d = new Date()) {
  const h = d.getHours();
  return h >= 5 && h < 12 ? 'Günaydın' : h >= 12 && h < 18 ? 'İyi günler' : h >= 18 && h < 23 ? 'İyi akşamlar' : 'İyi geceler';
}
function welcomeHTML() {
  const name = me.user && me.user.name && me.user.role !== 'admin' ? ', ' + esc(me.user.name.split(' ')[0]) : '';
  const info = docTotal === null ? 'Kurum kaynaklarının durumu henüz doğrulanamadı.'
    : !isAdminUser() ? 'Kurum belgelerinin içeriği gizlidir; sorunuz belgelerde aranmaz. Onaylı kaynakların adlarını “Kaynak seç” bölümünde görebilirsiniz.'
    : docTotal ? 'Sorularınız için kurum belgelerini tararım. Dilerseniz aramayı kaynak seçerek daraltabilirsiniz.'
    : me.features.strict ? 'Aranabilir kurum belgesi yok. Belgeler hazır olana kadar kurum kaynaklı yanıt veremem.'
    : 'Henüz aranabilir kurum belgesi yok. Şimdilik genel bilgiye dayanarak cevap veriyorum.';
  return `<section class="welcome" aria-labelledby="welcomeTitle">
    <img src="/static/logo.svg?v=3" alt="">
    <h2 id="welcomeTitle">${greeting()}${name}. Sağlıkla ilgili ne öğrenmek istersiniz?</h2>
    <p>${info}</p>
    <ul class="suggest">${SUGGEST.map(([cat, q]) => `<li><button type="button" data-q="${esc(q)}"><small>${cat}</small>${esc(q)}</button></li>`).join('')}</ul>
    ${me.features.strict ? '<p class="hint note">Bu sistemde yalnızca kurum dokümanlarındaki bilgilerle cevap verilir.</p>' : ''}
  </section>`;
}
function userHTML(m) {
  const files = (m.files || []).length ? `<ul class="msg-files">${m.files.map(f => `<li class="att">${I(f.kind === 'image' ? 'image' : 'file', 'icon-sm')}<span>${esc(f.name)}</span></li>`).join('')}</ul>` : '';
  const scope = m.filters ? `<div class="scope-note">${esc(filterText(m.filters))}</div>` : '';
  return `<div class="msg msg-user"><h3 class="sr-only">Siz</h3>${scope}${files}${m.content ? `<div class="bubble">${esc(m.content)}</div>` : ''}</div>`;
}
const VERIFY = {
  ok: ['badge-ok', 'shield', 'Otomatik kontrolde sorun bulunmadı', 'Yanıttaki atıflar ve sayılar otomatik kontrol edildi.'],
  warn: ['badge-warn', 'warn', 'Dikkat: doğrulanamayan ifade var', 'Aşağıdaki ifadeleri resmi kaynaktan ya da hekiminizden teyit edin.'],
  unknown: ['badge-muted', 'info', 'Otomatik doğrulama tamamlanamadı', 'Bilgiyi resmi kaynaktan teyit edin.'],
  general: ['badge-warn', 'info', 'Genel bilgi · kurum dokümanlarına dayanmıyor', 'Bu cevap kurum dokümanlarıyla doğrulanamadı. Önemli kararlar için hekiminize danışın.'],
  image: ['badge-info', 'image', 'Fotoğraf yorumu · otomatik doğrulanamaz', 'Fotoğraftan tanı konulamaz. Hekiminize danışın.'],
  fixed: ['badge-muted', 'info', 'Kurum dokümanlarında bulunamadı', ''],
  filtered: ['badge-muted', 'info', 'Seçili kaynaklarda bulunamadı', 'Filtreleri değiştirerek yeniden deneyebilirsiniz.'],
  restricted: ['badge-info', 'shield', 'Belge içeriği gizli · yalnız onaylı kaynak adları', 'Sorunuz belgelerde aranmadı; yapay zekâ yanıtı üretilmedi.'],
};
function checksHTML(m) {
  if (m.verifying) return `<div class="checks"><span class="badge badge-muted">${I('spinner', 'icon-sm', 'spin')}Kaynaklarla doğrulanıyor…</span></div>`;
  if (!canRenderAssistant(m)) return `<div class="checks"><span class="badge badge-muted">${I('info', 'icon-sm')}Eski yanıt gizlendi</span></div>`;
  const v = !m.citationsChecked && m.mode === 'dokuman' ? {status: 'unknown'} : m.verify;
  if (!v || !VERIFY[v.status]) return '';
  const [cls, ic, label, tip] = VERIFY[v.status];
  const visibleIssues = isAdminUser() ? (v.issues || []) : [];
  const issues = visibleIssues.length ? `<ul class="issues" aria-label="Doğrulanamayan ifadeler">${visibleIssues.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';
  return `<div class="checks"><span class="badge ${cls}" title="${esc(tip)}">${I(ic, 'icon-sm')}${label}</span>${tip && v.status !== 'ok' ? `<span class="hint">${esc(tip)}</span>` : ''}</div>${issues}`;
}
function sourcesHTML(m, id) {
  if (!canRenderAssistant(m)) return '';
  const s = m.citationsChecked ? m.sources : []; if (!s.length) return '';
  return `<ol class="sources" aria-label="Yanıttaki atıflar">${s.map((x, k) => `<li class="src" id="ref-${id}-${k + 1}"><b class="n" aria-hidden="true">${k + 1}</b><span>${esc(x.name)}</span></li>`).join('')}</ol>`;
}
function actionsHTML(m, isLast) {
  const meta = [m.ms ? (m.ms / 1000).toFixed(1) + ' sn' : '', m.stopped ? 'durduruldu' : ''].filter(Boolean).join(' · ');
  const copyBtn = canRenderAssistant(m) ? `<button class="icon-btn" data-act="copy" aria-label="Cevabı kopyala" title="Kopyala">${I('copy', 'icon-sm')}</button>` : '';
  return `<div class="actions">${copyBtn}` +
    (isLast ? `<button class="icon-btn" data-act="redo" aria-label="Cevabı yeniden oluştur" title="Yeniden oluştur">${I('redo', 'icon-sm')}</button>` : '') +
    (meta ? `<span class="meta">${meta}</span>` : '') + '</div>';
}
function botBody(m, id) {
  if (!canRenderAssistant(m)) return `<div class="md"><p class="hint">${esc(HIDDEN_LEGACY_MSG)}</p></div>`;
  CITE = { list: m.citationsChecked ? m.sources : [], id };
  EMK = typeof m.emergency === 'string' ? m.emergency : 'acil';
  const banner = m.emergency && !EMERGENCY_RE.test((m.content || '').trim().replace(/\*/g, '')) ? emergencyHTML() : '';
  return banner + `<div class="md">${md(m.content || '')}</div>`;
}
function botHTML(m, i, isLast) {
  return `<div class="msg msg-bot" data-i="${i}"><img src="/static/logo.svg?v=3" alt=""><div class="content">
    <h3 class="sr-only">Asistan</h3><div class="body">${botBody(m, 'm' + i)}</div>
    <div class="foot">${checksHTML(m)}${sourcesHTML(m, 'm' + i)}${actionsHTML(m, isLast)}</div></div></div>`;
}
function renderThread() {
  const c = current();
  $('topTitle').textContent = c ? c.title : 'Yeni sohbet';
  document.title = (c ? c.title + ' · ' : '') + 'Halk Sağlığı Asistanı';
  if (!c || !c.messages.length) { $('thread').innerHTML = welcomeHTML(); updateScroll(); return; }
  const lastBot = c.messages.length - 1;
  $('thread').innerHTML = c.messages.map((m, i) => m.role === 'user' ? userHTML(m) : botHTML(m, i, i === lastBot)).join('');
  scrollBottom(false);
}
$('thread').addEventListener('click', (e) => {
  const sug = e.target.closest('[data-q]'); if (sug) { submit(sug.dataset.q); return; }
  const act = e.target.closest('[data-act]'); if (!act) return;
  const c = current(); const wrap = act.closest('.msg-bot'); const m = c && c.messages[+wrap.dataset.i]; if (!m) return;
  if (act.dataset.act === 'copy') {
    if (!canRenderAssistant(m)) { toast('Gizli eski yanıt kopyalanamaz', true); return; }
    navigator.clipboard.writeText(m.content).then(() => toast('Panoya kopyalandı'), () => toast('Kopyalanamadı', true));
  } else if (act.dataset.act === 'redo' && !busy) {
    const i = +wrap.dataset.i;
    if (i !== c.messages.length - 1 || c.messages[i - 1]?.role !== 'user') return;
    if (activeFilters.version && c.messages[i - 1].attachments?.length) {
      toast('Ekli soruyu yinelemek için önce filtreleri kaldırın.', true); return;
    }
    c.messages.splice(i, 1);
    c.messages[i - 1].filters = activeFilters.version ? activeFilters : undefined;
    save(); renderThread(); generate(c);
  }
});
function newChat() {
  if (busy) stop();
  currentId = null; pending = []; setFilters({}); renderAtts(); renderThread(); renderHistory(); closeSide(); $('q').focus();
}
$('newChat').addEventListener('click', newChat);

/* ---------- Gönderme ve akış ---------- */
const announce = (t) => { $('announce').textContent = ''; setTimeout(() => { $('announce').textContent = t; }, 50); };
async function submit(text) {
  text = (text ?? $('q').value).trim();
  const ready = pending.filter(p => p.id);
  if (busy || (!text && !ready.length)) return;
  if (pending.some(p => p.loading)) { toast('Dosyalar yükleniyor, lütfen bekleyin', true); return; }
  if (ready.length && activeFilters.version) { toast('Eki veya kaynak filtrelerini kaldırın.', true); return; }
  let c = current();
  if (!c) { c = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), title: '', messages: [], updated: Date.now() }; chats.unshift(c); currentId = c.id; }
  if (!c.title) c.title = (text || ready[0].name).slice(0, 60);
  c.messages.push({ role: 'user', content: text, filters: activeFilters.version ? activeFilters : undefined,
    attachments: ready.map(p => p.id), files: ready.map(p => ({ name: p.name, kind: p.kind })) });
  c.updated = Date.now(); chats = [c, ...chats.filter(x => x.id !== c.id)]; save();
  $('q').value = ''; autosize(); pending = []; renderAtts();
  renderThread(); renderHistory();
  await generate(c);
}
async function generate(c) {
  const t0 = performance.now();
  const m = { role: 'assistant', content: '', sources: [], mode: '', verify: null, emergency: false };
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-bot';
  wrap.innerHTML = `<img src="/static/logo.svg?v=3" alt=""><div class="content"><h3 class="sr-only">Asistan</h3>
    <div class="body"><div class="status-line"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span><span data-phase>Kaynaklar taranıyor</span><span data-elapsed></span></div></div><div class="foot"></div></div>`;
  $('thread').querySelectorAll('[data-act="redo"]').forEach(b => b.remove());
  $('thread').appendChild(wrap); scrollBottom(true);
  const body = wrap.querySelector('.body'), foot = wrap.querySelector('.foot');
  const phase = (t) => { const p = wrap.querySelector('[data-phase]'); if (p) p.textContent = t; };
  timer = setInterval(() => { const el = wrap.querySelector('[data-elapsed]'); if (el) el.textContent = '· ' + Math.round((performance.now() - t0) / 1000) + ' sn'; }, 1000);
  setBusy(true); controller = new AbortController(); announce('Cevap hazırlanıyor');
  const epoch = sessionEpoch;
  let failed = null, raf = 0, mismatch = false;
  const paint = () => { raf = 0; const stick = nearBottom(); body.innerHTML = withCaret(botBody(m, 'live')); if (stick) scrollBottom(false); };
  try {
    const filters = c.messages[c.messages.length - 1].filters;
    let start = c.messages.length - 1;
    // Filtre değiştiğinde önceki kapsamdaki konuşmayı yeni soruya katma.
    if (!filters) {
      while (start > 1 && !c.messages[start - 2].filters && c.messages[start - 2].role === 'user') start -= 2;
    }
    const r = await fetch('/api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-HS': '1' }, signal: controller.signal,
      body: JSON.stringify({ filters, messages: c.messages.slice(start).filter(x => x.role === 'user' || canRenderAssistant(x)).map(({ role, content, attachments }) => ({ role, content, attachments: attachments || [] })) }),
    });
    if (!r.ok) {
      let d = {}; try { d = await r.json(); } catch { /* boş */ }
      if (r.status === 401 || r.status === 403) mismatch = true;
      const e = new Error(d.error || 'Cevap alınamadı'); e.data = d; throw e;
    }
    const reader = r.body.getReader(), dec = new TextDecoder(); let buf = '';
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true }); const lines = buf.split('\n'); buf = lines.pop();
      for (const l of lines) {
        if (!l) continue;
        let p;
        try { p = JSON.parse(l); } catch { continue; }
        if (p.sources && !p.done) {
          m.mode = p.mode; m.emergency = p.emergency || false;
          phase(p.candidate_count ? 'İlgili belgeler bulundu, cevap yazılıyor'
            : p.mode === 'genel' ? 'Kurum dokümanlarında bulunamadı, genel bilgiyle yazılıyor' : 'Cevap yazılıyor');
        }
        if (p.phase === 'queue') phase('Sırada bekleniyor…');
        if (p.audience) {
          // Başka sekmede giriş/çıkış yapıldıysa yanıt bu görünümün rolüne ait değildir: gösterme, saklama.
          if (p.audience !== (isAdminUser() ? 'admin-v1' : 'public-v1') || (m.audience && m.audience !== p.audience)) {
            mismatch = true; throw new Error('Oturum başka bir sekmede değişti. Sorunuzu yeniden gönderin.');
          }
          m.audience = p.audience;
        }
        if (p.t) { m.content += p.t; if (!raf) raf = requestAnimationFrame(paint); }
        if (p.replace !== undefined) { m.content = p.replace; if (!raf) raf = requestAnimationFrame(paint); }
        if (p.phase === 'verifying') {
          m.verifying = true; cancelAnimationFrame(raf); raf = 0; body.innerHTML = botBody(m, 'live'); foot.innerHTML = checksHTML(m);
          announce('Cevap yazıldı, kaynaklarla doğrulanıyor');
        }
        if (p.error) throw new Error(p.error);
        if (p.done) {
          m.verifying = false; m.verify = p.verify; if (!p.audience) m.audience = '';
          m.sources = (p.sources_final || []).filter(x => m.content.includes(`[Kaynak: ${x.name}]`)).map(x => ({name: x.name}));
          m.citationsChecked = true;
        }
      }
    }
  } catch (err) {
    if (err.name === 'AbortError') m.stopped = true;
    else failed = err;
  }
  cancelAnimationFrame(raf); clearInterval(timer); setBusy(false); controller = null; m.verifying = false;
  if (epoch !== sessionEpoch) return; // kimlik değişti: yanıt ne gösterilir ne saklanır
  if (mismatch) { m.content = ''; m.audience = ''; if (await syncSession() || epoch !== sessionEpoch) return; }
  if (failed && !m.content) {
    const d = failed.data || {};
    body.innerHTML = `<div class="err-box" role="alert"><strong>Cevap alınamadı.</strong> ${esc(failed.message)}
      ${d.need_login ? '<br><button class="btn btn-primary" data-login>Giriş yap</button>' : ''}</div>`;
    const b = body.querySelector('[data-login]'); if (b) b.addEventListener('click', () => openLogin('Devam etmek için giriş yapın.'));
    announce('Cevap alınamadı');
    if (d.need_login) openLogin(failed.message);
    return;
  }
  if (!m.content) { body.innerHTML = '<p class="hint">Cevap durduruldu.</p>'; return; }
  if (failed) m.verify = { status: 'unknown', issues: ['Cevap tamamlanamadı: ' + failed.message] };
  m.ms = Math.round(performance.now() - t0);
  delete m.verifying;
  c.messages.push(m); c.updated = Date.now(); save();
  wrap.dataset.i = c.messages.length - 1;
  body.innerHTML = botBody(m, 'live');
  foot.innerHTML = checksHTML(m) + sourcesHTML(m, 'live') + actionsHTML(m, true);
  const vs = m.verify && VERIFY[m.verify.status];
  announce('Cevap hazır.' + (vs ? ' ' + vs[2] + '.' : ''));
  renderHistory();
}
function stop() { if (controller) controller.abort(); }
function setBusy(b) {
  busy = b; const s = $('send');
  $('filterBtn').disabled = $('clearFilters').disabled = $('docsBtn').disabled = b;
  s.classList.toggle('stop', b); s.setAttribute('aria-label', b ? 'Durdur' : 'Gönder');
  s.innerHTML = b ? I('stop') : I('up');
  s.disabled = !b && !$('q').value.trim() && !pending.some(p => p.id);
}

/* ---------- Kaydırma ---------- */
const sc = $('scroller');
const nearBottom = () => sc.scrollHeight - sc.scrollTop - sc.clientHeight < 120;
function scrollBottom(smooth) { sc.style.scrollBehavior = smooth && !reduceMQ.matches ? 'smooth' : 'auto'; sc.scrollTop = sc.scrollHeight; }
function updateScroll() { document.querySelector('.top').classList.toggle('scrolled', sc.scrollTop > 4); $('toBottom').hidden = nearBottom() || !current(); }
sc.addEventListener('scroll', updateScroll, { passive: true });
$('toBottom').addEventListener('click', () => scrollBottom(true));

/* ---------- Yazma alanı ---------- */
const q = $('q');
function autosize() { q.style.height = 'auto'; q.style.height = Math.min(q.scrollHeight, 220) + 'px'; if (!busy) setBusy(false); }
q.addEventListener('input', autosize);
q.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!busy) submit(); } });
$('form').addEventListener('submit', (e) => { e.preventDefault(); if (busy) stop(); else submit(); });
document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); newChat(); }
  else if (e.key === 'Escape' && busy && !document.querySelector('dialog[open]')) stop();
});

/* ---------- Ekler ---------- */
function renderAtts() {
  $('atts').innerHTML = pending.map(p => `<li class="att${p.loading ? ' loading' : ''}">${p.loading ? I('spinner', 'icon-sm', 'spin') : I(p.kind === 'image' ? 'image' : 'file', 'icon-sm')}
    <span>${esc(p.name)}${p.loading ? ' (yükleniyor)' : ''}</span>
    <button type="button" class="icon-btn" data-rm="${esc(p.key)}" aria-label="${esc(p.name)} dosyasını kaldır">${I('x', 'icon-sm')}</button></li>`).join('');
  setBusy(busy);
}
$('atts').addEventListener('click', (e) => {
  const b = e.target.closest('[data-rm]'); if (!b) return;
  pending = pending.filter(p => p.key !== b.dataset.rm); renderAtts(); q.focus();
});
function canAttach() { return !!me.user || !!me.features.guest_attachments; }
$('attachBtn').addEventListener('click', () => {
  if (activeFilters.version) { toast('Ek yüklemek için kaynak filtresini kaldırın.', true); return; }
  if (!canAttach()) { openLogin('Dosya ve fotoğraf eklemek için giriş yapın.'); return; }
  $('fileIn').click();
});
$('fileIn').addEventListener('change', (e) => { addFiles([...e.target.files]); e.target.value = ''; });
const IMG_EXT = ['.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif', '.gif', '.bmp', '.tif', '.tiff'];
async function addFiles(files) {
  if (!files.length) return;
  if (activeFilters.version) { toast('Ek yüklemek için kaynak filtresini kaldırın.', true); return; }
  if (!canAttach()) { openLogin('Dosya ve fotoğraf eklemek için giriş yapın.'); return; }
  for (const f of files.slice(0, 5)) {
    const name = f.name || 'yapistirilan-gorsel.png';
    const ext = '.' + (name.split('.').pop() || '').toLowerCase();
    if (!me.attach_types.includes(ext)) { toast(`${name}: bu dosya türü eklenemez`, true); continue; }
    if (f.size > 15 * 1024 * 1024) { toast(`${name}: en fazla 15 MB olabilir`, true); continue; }
    const p = { key: Math.random().toString(36).slice(2), name, kind: IMG_EXT.includes(ext) ? 'image' : 'doc', loading: true };
    pending.push(p); renderAtts();
    try {
      const d = await api('/api/attach?name=' + encodeURIComponent(name), { method: 'POST', raw: f });
      Object.assign(p, { id: d.id, kind: d.kind, loading: false });
      if (d.truncated) toast(`${name} uzun olduğu için ilk bölümü kullanılacak`);
      announce(`${name} eklendi`);
    } catch (err) {
      pending = pending.filter(x => x !== p);
      toast(`${name}: ${err.message}`, true);
      if (err.data && err.data.need_login) openLogin(err.message);
    }
    renderAtts();
  }
}
q.addEventListener('paste', (e) => {
  const files = [...(e.clipboardData?.files || [])];
  if (files.length) { e.preventDefault(); addFiles(files); }
});
const form = $('form');
form.addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); });
form.addEventListener('drop', (e) => { if (e.dataTransfer.files.length) { e.preventDefault(); addFiles([...e.dataTransfer.files]); } });

/* ---------- Mobil menü ---------- */
function openSide() { document.body.classList.add('side-open'); $('scrim').hidden = false; $('menuBtn').setAttribute('aria-expanded', 'true'); $('newChat').focus(); }
function closeSide() { if (!document.body.classList.contains('side-open')) return; document.body.classList.remove('side-open'); $('scrim').hidden = true; $('menuBtn').setAttribute('aria-expanded', 'false'); }
$('menuBtn').addEventListener('click', openSide);
$('sideClose').addEventListener('click', () => { closeSide(); $('menuBtn').focus(); });
$('scrim').addEventListener('click', closeSide);
document.addEventListener('keydown', e => { if (e.key === 'Escape' && document.body.classList.contains('side-open')) { closeSide(); $('menuBtn').focus(); } });

/* ---------- Diyaloglar ---------- */
document.querySelectorAll('dialog').forEach(d => {
  d.addEventListener('click', (e) => { if (e.target === d && !d.dataset.locked) d.close(); });
  d.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => d.close()));
  d.addEventListener('cancel', (e) => { if (d.dataset.locked) e.preventDefault(); });
});
/* ---------- Bilgi kaynakları ---------- */
let activeFilters = {}, options = null, docsRequest = 0;
const fields = {theme: $('filterTheme'), category: $('filterCategory'), source: $('filterSource')};
function filterText(f) { return [f.theme, f.category, f.source].filter(Boolean).join(' · '); }
function setFilters(filters) {
  activeFilters = filters;
  const text = filterText(filters);
  $('filterSummary').textContent = text || 'Tüm kaynaklar';
  $('filterSummary').title = text;
  $('clearFilters').hidden = !text;
  $('filterBtn').textContent = text ? 'Filtreleri düzenle' : 'Kaynak seç';
}
function openFilters() {
  closeSide(); loadDocs(); $('docsDlg').showModal();
}
$('docsBtn').addEventListener('click', openFilters);
$('filterBtn').addEventListener('click', openFilters);
$('clearFilters').addEventListener('click', () => setFilters({}));
$('resetFilters').addEventListener('click', () => { setFilters({}); $('docsDlg').close(); });
$('filterForm').addEventListener('submit', e => {
  e.preventDefault();
  if (!options || $('applyFilters').disabled) return;
  const selected = {};
  for (const [key, select] of Object.entries(fields)) if (select.value) selected[key] = select.value;
  if (Object.keys(selected).length) selected.version = options.version;
  setFilters(selected); $('docsDlg').close(); q.focus();
});

async function loadDocs() {
  const request = ++docsRequest;
  options = null;
  $('applyFilters').disabled = true;
  $('docList').replaceChildren();
  $('filterStatus').textContent = 'Kaynaklar yükleniyor…';
  for (const select of Object.values(fields)) {
    select.replaceChildren(new Option('Tümü', '')); select.disabled = true;
  }
  try {
    const d = await api('/api/docs');
    if (request !== docsRequest) return;
    $('docCount').textContent = d.docs.length;
    const oldTotal = docTotal; docTotal = d.docs.length;
    if (oldTotal !== docTotal && document.querySelector('.welcome')) $('thread').innerHTML = welcomeHTML();
    for (const doc of d.docs) {
      const li = document.createElement('li');
      li.textContent = doc.name; $('docList').append(li);
    }
    for (const x of d.excluded || []) {
      const li = document.createElement('li');
      li.textContent = `${x.name}: kullanılmıyor (${x.reason})`; $('docList').append(li);
    }
    options = d.filters;
    const notes = [];
    const stale = activeFilters.version && activeFilters.version !== options.version;
    if (stale) notes.push('Kaynaklar değişti. Seçimi yenileyin veya filtreleri kaldırın.');
    if (options.state === 'unconfigured') notes.push('Onaylı kaynak dizini yapılandırılmadı.');
    if (options.state === 'missing') notes.push('Ana kaynak dizini bulunamadı.');
    if (options.state === 'invalid') notes.push('Ana kaynak dizini okunamadı.');
    if (options.excluded) notes.push('Onayı, sürümü veya dosya özeti geçerli olmayan belgeler kullanılmaz.');
    if (!docTotal) notes.push('Kullanılabilir onaylı belge yok. Kaynak filtreleri kullanılamıyor.');
    else {
      if (!options.themes.length) notes.push('Güvenilir tema bilgisi yok.');
      if (!options.categories.length) notes.push('Güvenilir kategori bilgisi yok.');
      if (options.state === 'ok' && options.partial) notes.push('Eksik bilgisi olan belgeler ilgili filtrede yer almaz.');
      notes.push(!isAdminUser() ? 'Filtreler onaylı kaynak adlarını listeler; belge içeriği aranmaz.'
        : 'Filtreli soruda yalnızca seçili kaynaklar kullanılır. Önceki mesajlar ve ekler kapsam dışıdır.');
    }
    $('filterStatus').textContent = notes.join('\n');
    for (const [key, values] of Object.entries({theme: options.themes, category: options.categories, source: options.sources})) {
      const select = fields[key];
      for (const value of values) select.add(new Option(value, value));
      if (!stale && activeFilters[key]) select.value = activeFilters[key];
      select.disabled = !values.length;
    }
    $('applyFilters').disabled = !docTotal || !!stale || !activeFilters.version;
  } catch {
    if (request !== docsRequest) return;
    options = null; docTotal = null; $('docCount').textContent = '—';
    if (document.querySelector('.welcome')) $('thread').innerHTML = welcomeHTML();
    $('filterStatus').textContent = 'Kaynaklar yüklenemedi. Mevcut filtreler korunuyor. Yeniden açarak deneyin.';
  }
}
$('filterForm').addEventListener('change', () => {
  $('applyFilters').disabled = !options || !Object.values(fields).some(select => select.value);
});

/* ---------- Hesap ve giriş ---------- */
function renderAccount() {
  const u = me.user;
  if (!u) {
    $('account').innerHTML = `<button class="btn btn-primary" id="loginBtn">Giriş yap</button>`;
    $('loginBtn').addEventListener('click', () => { closeSide(); openLogin(); });
    $('topActions').innerHTML = `<button class="btn btn-ghost only-mobile" id="loginTop">Giriş yap</button>`;
    $('loginTop').addEventListener('click', () => openLogin());
    return;
  }
  const initial = (u.name || u.email || '?').trim().charAt(0).toLocaleUpperCase('tr');
  $('account').innerHTML = `<div class="user-row"><span class="avatar" aria-hidden="true">${esc(initial)}</span>
    <div class="who"><strong>${esc(u.name || u.email)}</strong><span>${esc(u.role === 'admin' ? 'Yönetici' : u.email)}</span></div>
    <button class="icon-btn" id="logoutBtn" aria-label="Çıkış yap" title="Çıkış yap">${I('logout')}</button></div>`;
  $('logoutBtn').addEventListener('click', logout);
  $('topActions').innerHTML = u.role === 'admin' ? `<a class="btn btn-ghost" href="/admin">${I('panel', 'icon-sm')}Yönetim paneli</a>` : '';
}
async function logout() {
  if (busy) stop();
  sessionEpoch++; chats = []; currentId = null; chatsOwner = null;
  try { await api('/api/auth/logout', { method: 'POST', body: {} }); } catch { /* yine de çık */ }
  me.user = null; await loadMe(); loadChats(); renderAll(); loadDocs(); toast('Çıkış yapıldı');
}
function openLogin(reason, state = { step: 'choose' }) {
  const dlg = $('loginDlg');
  $('loginSub').textContent = reason || 'Sohbetlerinizi saklamak, dosya ve fotoğraf ekleyebilmek için giriş yapın.';
  const locked = !me.features.guest && !me.user;
  dlg.dataset.locked = locked ? '1' : '';
  dlg.querySelector('[data-close]').hidden = locked;
  renderLogin(state);
  if (!dlg.open) dlg.showModal();
}
function renderLogin(state) {
  const f = me.features, body = $('loginBody');
  if (state.step === 'code') {
    $('loginTitle').textContent = 'E-postanızı kontrol edin';
    $('loginSub').textContent = `${state.email} adresine 6 haneli bir giriş kodu gönderdik. Kod 10 dakika geçerlidir.`;
    body.innerHTML = `<form id="codeForm" class="login-stack" novalidate>
      <div class="field"><label for="code">Giriş kodu</label>
        <input class="input code-input" id="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required aria-describedby="codeErr">
        <p class="error-text" id="codeErr" role="alert"></p></div>
      <button class="btn btn-primary btn-block" type="submit">Doğrula ve giriş yap</button>
      <button class="btn btn-quiet btn-block" type="button" id="backBtn">Farklı e-posta kullan</button></form>`;
    $('code').focus();
    $('backBtn').addEventListener('click', () => renderLogin({ step: 'choose' }));
    $('codeForm').addEventListener('submit', async (e) => {
      e.preventDefault(); const code = $('code').value.replace(/\D/g, '');
      if (code.length !== 6) { $('codeErr').textContent = '6 haneli kodu girin.'; $('code').setAttribute('aria-invalid', 'true'); return; }
      const btn = e.target.querySelector('[type=submit]'); btn.disabled = true;
      try { await api('/api/auth/email/verify', { method: 'POST', body: { email: state.email, code } }); await afterLogin(); }
      catch (err) { $('codeErr').textContent = err.message; $('code').setAttribute('aria-invalid', 'true'); $('code').focus(); }
      btn.disabled = false;
    });
    return;
  }
  $('loginTitle').textContent = "Halk Sağlığı Asistanı'na hoş geldiniz";
  let h = '<div class="login-stack">';
  if (state.error) h += `<div class="alert alert-danger" role="alert">${I('warn')}<span>${esc(state.error)}</span></div>`;
  if (f.google) h += `<a class="btn btn-google btn-block" href="/auth/google">${GOOGLE}Google ile devam et</a>`;
  if (f.email) {
    if (f.google) h += '<div class="or">veya</div>';
    h += `<form id="emailForm" novalidate><div class="field"><label for="email">E-posta adresi</label>
      <input class="input" id="email" type="email" autocomplete="email" inputmode="email" required aria-describedby="emailErr" placeholder="ornek@eposta.com">
      <p class="error-text" id="emailErr" role="alert"></p></div>
      <button class="btn btn-primary btn-block" type="submit">${I('mail', 'icon-sm')}E-posta ile devam et</button></form>`;
  }
  if (!f.google && !f.email) h += '<p class="hint">Giriş seçenekleri henüz yönetici tarafından ayarlanmadı.</p>';
  if (f.guest) h += `<div class="or">ya da</div><button class="btn btn-ghost btn-block" type="button" id="guestBtn">Misafir olarak devam et</button>`;
  h += '<p class="login-legal">Giriş yaptığınızda size yalnızca giriş kodu ve yeni giriş bildirimi e-postası gönderilir.</p></div>';
  body.innerHTML = h;
  const g = $('guestBtn'); if (g) g.addEventListener('click', () => { $('loginDlg').close(); q.focus(); });
  const ef = $('emailForm');
  if (ef) {
    $('email').focus();
    ef.addEventListener('submit', async (e) => {
      e.preventDefault(); const email = $('email').value.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) { $('emailErr').textContent = 'Geçerli bir e-posta adresi girin.'; $('email').setAttribute('aria-invalid', 'true'); return; }
      const btn = ef.querySelector('[type=submit]'); btn.disabled = true;
      try { await api('/api/auth/email/start', { method: 'POST', body: { email } }); renderLogin({ step: 'code', email }); }
      catch (err) { $('emailErr').textContent = err.message; $('email').setAttribute('aria-invalid', 'true'); btn.disabled = false; }
    });
  } else if (g) g.focus();
}
async function afterLogin() {
  await loadMe(); loadChats(); renderAll(); loadDocs();
  $('loginDlg').dataset.locked = ''; if ($('loginDlg').open) $('loginDlg').close();
  toast('Giriş yapıldı'); announce('Giriş yapıldı'); q.focus();
}

/* ---------- Bildirim ---------- */
let toastT;
function toast(msg, err) {
  const t = $('toast'); t.classList.toggle('err', !!err);
  t.innerHTML = I(err ? 'warn' : 'check', 'icon-sm') + esc(msg); t.classList.add('show');
  clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('show'), err ? 4000 : 2000);
}

/* ---------- Başlat ---------- */
async function loadMe() {
  try { me = await api('/api/me'); } catch { me = { user: null, features: { guest: true }, attach_types: [] }; }
}
// Başka sekmede giriş, çıkış veya rol değişimi olduysa bellekteki sohbetleri bırakıp görünümü yenile.
async function syncSession() {
  const id = (v) => v.user ? [v.user.email, v.user.role, v.user.must_change].join('|') : '';
  let next;
  try { next = await api('/api/me'); } catch { return false; }
  if (id(next) === id(me)) return false;
  me = next; pending = []; loadChats(); renderAtts(); renderAll(); loadDocs();
  toast('Oturum değişti; görünüm yenilendi');
  return true;
}
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') syncSession(); });
function renderAll() { renderAccount(); renderHistory(); renderThread(); setBusy(false); }
const LOGIN_ERRORS = {
  dogrulanamadi: 'Google girişi doğrulanamadı. Lütfen tekrar deneyin.',
  baglanti: 'Google ile iletişim kurulamadı. Lütfen tekrar deneyin.',
  eposta: 'Google hesabının e-postası doğrulanmamış.',
  yetkisiz: 'Bu hesapla buradan giriş yapılamaz.',
  devre_disi: 'Bu hesap yönetici tarafından devre dışı bırakıldı.',
  hesap_uyusmuyor: 'Bu e-posta başka bir Google hesabıyla eşleşmiş.',
  sinir: 'Çok fazla giriş denemesi. Lütfen biraz sonra tekrar deneyin.',
  hata: 'Giriş yapılamadı. Lütfen tekrar deneyin.',
};
(async function init() {
  applyTheme(); setBusy(false);
  if (/Mac|iPhone|iPad/.test(navigator.platform)) document.querySelector('#newChat kbd').textContent = '⌘K';
  await loadMe(); loadChats(); renderAll(); loadDocs();
  const params = new URLSearchParams(location.search);
  const g = params.get('giris');
  if (g) history.replaceState(null, '', '/');
  if (g === 'tamam') toast('Giriş yapıldı');
  else if (g === 'hata') openLogin('', { step: 'choose', error: LOGIN_ERRORS[params.get('kod')] || LOGIN_ERRORS.hata });
  else if (!me.user && (!me.features.guest || !sessionStorage.getItem('hs.login.shown'))) {
    // ChatGPT'deki gibi: misafire oturum başına bir kez giriş önerisi
    sessionStorage.setItem('hs.login.shown', '1'); openLogin();
  } else q.focus();
})();
