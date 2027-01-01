'use strict';
const app = document.getElementById('app'), nav = document.getElementById('nav'), notice = document.getElementById('notice'), toastBox = document.getElementById('toast');
let C = null, gen = 0, want = '', joinInfo = null, listScroll = 0, toastTimer = 0, shown = '';
const F = { q: '', cat: '', area: '', max: '', free: false, open: false };
// 화면 언어. 처음에는 기기 언어를 따르고, 고르면 기억합니다.
let LANG = (navigator.language || '').startsWith('ja') ? 'ja' : 'ko';
try { LANG = localStorage.getItem('lang') || LANG; } catch (e) { /* 저장할 수 없으면 기기 언어를 씁니다 */ }
const LOC = LANG === 'ja' ? 'ja-JP' : 'ko-KR';
const RULES = [[/^(.+?)[을를] (\d+)자 이상 넣어 주세요\.$/, '{0}을/를 {1}자 이상 넣어 주세요.'], [/^(.+?)[을를] 넣어 주세요\.$/, '{0}을/를 넣어 주세요.'], [/^(.+?)[은는] (\d+)자까지 쓸 수 있습니다\.$/, '{0}은/는 {1}자까지 쓸 수 있습니다.'],
  [/^(.+?)[을를] 골라 주세요\.$/, '{0}을/를 골라 주세요.'], [/^(.+?)[을를] 다시 확인해 주세요\.$/, '{0}을/를 다시 확인해 주세요.'], [/^사진은 (\d+)장까지 올릴 수 있습니다\.$/, '사진은 {0}장까지 올릴 수 있습니다.']];
// T는 우리가 쓴 문장만 옮깁니다. 회원이 쓴 글에는 쓰지 않습니다.
function T(s, ...a) {
  if (LANG === 'ja') {
    const area = /^파리 (\d+)구$/.exec(s);
    if (area) return 'パリ' + area[1] + '区';
    if (!JA[s]) for (const [rx, k] of RULES) { const m = rx.exec(s); if (m && JA[k]) { s = k; a = m.slice(1).map((x) => JA[x] || x); break; } }
    s = JA[s] || s;
  }
  return s.replace(/\{(\d)\}/g, (_, n) => a[n]);
}
const SCORE = { 3: T('좋았어요'), 2: T('보통이에요'), 1: T('아쉬웠어요') };
const ST = [T('판매 중'), T('예약 중'), T('거래 완료')];

// 글자는 항상 글자로만 넣어 다른 회원이 쓴 내용이 코드로 실행되지 않게 합니다.
function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split('.'), e = document.createElement(name);
  if (cls.length) e.className = cls.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && !['list', 'type', 'for'].includes(k)) e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat(9).filter((x) => x != null && x !== false));
  return e;
}
const money = (c) => (c ? (c / 100).toLocaleString('ko-KR', { minimumFractionDigits: c % 100 ? 2 : 0, maximumFractionDigits: 2 }) + ' €' : T('무료 나눔'));
function ago(t) {
  const s = Date.now() / 1000 - t;
  return s < 60 ? T('방금') : s < 3600 ? T('{0}분 전', Math.floor(s / 60)) : s < 86400 ? T('{0}시간 전', Math.floor(s / 3600)) : s < 604800 ? T('{0}일 전', Math.floor(s / 86400)) : new Date(t * 1000).toLocaleDateString(LOC);
}
const when = (s) => new Date(s).toLocaleString(LOC, { month: 'long', day: 'numeric', weekday: 'long', hour: 'numeric', minute: '2-digit' });
const who = (n) => (n === '탈퇴한 회원' ? T(n) : n);
const until = (b) => (b.forever ? T('기한 없음') : T('{0}까지', new Date(b.until * 1000).toLocaleDateString(LOC)));
function toast(t) { toastBox.textContent = t; clearTimeout(toastTimer); toastTimer = setTimeout(() => { toastBox.textContent = ''; }, 3500); }

async function api(path, body, raw) {
  let r, d;
  try {
    r = await fetch('/api/' + path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': raw ? 'image/jpeg' : 'application/json' }, body: raw ? body : JSON.stringify(body) });
    d = await r.json();
  } catch (e) { throw new Error(T('서버에 연결하지 못했습니다. 서버가 켜져 있는지 확인해 주세요.')); }
  if (r.status === 401) { if (C) C.me = null; want = location.hash; go('#/login'); }
  if (!r.ok) throw new Error(T(d.error || '다시 시도해 주세요.'));
  return d;
}
function go(to) { if (location.hash === to) route(); else location.hash = to; }
async function refresh() { C = await api('me'); drawNav(); }
function drawNav() {
  const a = (to, name, n) => h('a', { href: to, 'aria-current': (to === '#/' ? ['', '#/'].includes(location.hash) : location.hash.startsWith(to === '#/doctors' ? '#/doctor' : to)) ? 'page' : null }, name, n ? h('span.n', { 'aria-label': T('새 메시지 {0}개', n) }, n) : null);
  const ban = C && C.me && C.me.ban;
  notice.replaceChildren(...(ban ? [h('section.line', { 'aria-label': T('이용 정지 안내') }, h('strong', null, T('이용이 정지되었습니다 ({0})', until(ban))), h('p.pre', null, T('이유: {0}', ban.reason)), h('p.sub', null, T('둘러보기, 내 정보 내려받기, 탈퇴는 할 수 있습니다.')), h('a', { href: '#/appeal', style: 'display:inline-block;padding:10px 0' }, T('이의 제기하기')))] : []));
  nav.replaceChildren(...[a('#/', T('둘러보기')), a('#/post', T('글쓰기')), a('#/chats', T('채팅'), C && C.unread), a('#/mine', T('내 거래')), a('#/doctors', T('의사')), C && C.me && C.me.admin ? a('#/admin', T('운영'), C.todo) : null, C && C.me ? a('#/account', T('계정')) : a('#/login', T('로그인'))].filter(Boolean));
}
function show(title, wide, ...kids) {
  const t = h('h1', { tabIndex: -1 }, title);
  app.className = wide ? 'wide' : '';
  app.replaceChildren(h('div.col', null, t, ...kids));
  document.title = T('{0} - 중고거래', title);
  if (shown) t.focus({ preventScroll: true });
  shown = title; scrollTo(0, 0);
}

// 입력 부품
const field = (label, input, hint) => h('label.f', null, label, input, hint && h('span.sub', { style: 'font-weight:400' }, hint));
const select = (opts, val, props) => { const s = h('select', props, opts.map((o) => (Array.isArray(o) ? h('option', { value: o[0] }, o[1]) : h('option', { value: o }, T(o))))); s.value = val; return s; };
const check = (label, on, props) => { const i = h('input', { type: 'checkbox', checked: !!on, ...props }), l = h('label.ck', null, i, label); l.input = i; return l; };
const errBox = () => h('p.err', { role: 'alert' });
function busy(btn, err, fn) {
  return async (e) => {
    if (e) e.preventDefault();
    if (btn.disabled) return;
    btn.disabled = true; err.textContent = '';
    try { await fn(); } catch (x) { err.textContent = x.message; } finally { btn.disabled = false; }
  };
}
// 되돌릴 수 없는 일은 한 번 더 묻습니다.
function twice(label, ask, fn, err) {
  let armed = false;
  const b = h('button.btn.bad', { type: 'button' }, label), run = busy(b, err, fn);
  b.addEventListener('click', () => { if (armed) return run(); armed = true; b.textContent = ask; setTimeout(() => { armed = false; b.textContent = label; }, 6000); });
  return b;
}
function pic(id, alt) { return id ? h('img.ph', { src: '/photo/' + id + '.jpg', alt: alt || '', loading: 'lazy' }) : h('span.ph', null, T('사진 없음')); }
function card(i, extra) {
  return h('li', null, h('a.card', { href: '#/item/' + i.id }, pic(i.photo), h('span', null, h('span.t', null, i.title), h('span.sub', null, T(i.area) + ', ' + ago(i.created)),
    h('span', { style: 'display:block' }, h('b', null, money(i.price)), i.status ? h('span.tag', null, ST[i.status]) : i.bundle ? h('span.tag', null, T('귀국 정리')) : null))), extra);
}

// 둘러보기
function vList(g, seller, name) {
  const out = h('ul.cards.grid'), note = h('p.sub', { role: 'status' }), more = h('button.btn', { type: 'button', hidden: true }, T('더 보기'));
  let last = 0, turn = 0, timer = 0;
  async function load(add) {
    const t = ++turn, p = new URLSearchParams();
    if (seller) { p.set('seller', seller); p.set('bundle', 1); } else for (const [k, v] of Object.entries(F)) if (v) p.set(k, v === true ? 1 : v.trim());
    if (add) p.set('before', last);
    try {
      const d = await api('items?' + p);
      if (t !== turn || g !== gen) return;
      if (!add) out.replaceChildren();
      out.append(...d.items.map((i) => card(i)));
      if (d.items.length) last = d.items[d.items.length - 1].id;
      more.hidden = !d.more;
      note.textContent = out.children.length ? '' : T('찾는 물건이 없습니다. 다른 이름이나 조건으로 찾아보세요.');
      if (!add && listScroll && !seller) { scrollTo(0, listScroll); listScroll = 0; }
    } catch (e) { if (t === turn) note.textContent = e.message; }
  }
  more.onclick = () => load(true);
  if (seller) { show(T('{0}의 귀국 정리', name), true, h('p.sub', null, T('한 사람이 내놓은 물건을 모아 봅니다.')), note, out, more); load(); return; }
  const soon = () => { clearTimeout(timer); timer = setTimeout(load, 250); };
  const chips = h('div.chips', { role: 'group', 'aria-label': T('종류') });
  const drawChips = () => chips.replaceChildren(...['', ...C.cats].map((c) => h('button.btn', { type: 'button', 'aria-pressed': String(F.cat === c), onclick: () => { F.cat = c; [...chips.children].forEach((b, k) => b.setAttribute('aria-pressed', String(['', ...C.cats][k] === c))); load(); } }, T(c || '전체'))));
  drawChips();
  const ck = (k, label) => check(label, F[k], { onchange: (e) => { F[k] = e.target.checked; load(); } });
  show(T('파리와 근교의 중고 물건'), true,
    h('input', { type: 'search', 'aria-label': T('물건 이름으로 찾기'), placeholder: T('물건 이름으로 찾기'), value: F.q, oninput: (e) => { F.q = e.target.value; soon(); } }), chips,
    h('details', { open: !!(F.area || F.max || F.free || F.open) }, h('summary', { style: 'min-height:44px;padding:10px 0;cursor:pointer' }, T('동네와 가격으로 좁히기')), h('div.col', null,
      h('div.two', null, field(T('동네'), select([['', T('모든 동네')], ...C.areas], F.area, { onchange: (e) => { F.area = e.target.value; load(); } })),
        field(T('최고 가격 (€)'), h('input', { inputMode: 'decimal', placeholder: T('제한 없음'), value: F.max, oninput: (e) => { F.max = e.target.value; soon(); } }))),
      h('div.row', null, ck('free', T('무료 나눔만')), ck('open', T('예약 중인 물건 숨기기'))))),
    note, out, more);
  load();
}

const hiddenBox = (d, id) => h('div.line.warn', null, h('strong', null, T('운영자가 이 글을 숨겼습니다')), h('p.pre', null, T('이유: {0}', d.hidden)), d.mine ? h('a', { href: '#/appeal/' + (typeof id === 'string' ? id : 'item/' + id), style: 'display:inline-block;padding:10px 0' }, T('이의 제기하기')) : null);
async function vItem(g, id) {
  const d = await api('items/' + id);
  if (g !== gen) return;
  const err = errBox(), s = d.seller;
  const like = h('button.btn', { type: 'button', 'aria-pressed': String(d.liked) }, d.liked ? T('찜했음') : T('찜하기'));
  like.onclick = busy(like, err, async () => { await api('items/' + id + '/like', { on: !d.liked }); d.liked = !d.liked; like.textContent = d.liked ? T('찜했음') : T('찜하기'); like.setAttribute('aria-pressed', String(d.liked)); });
  const talk = h('button.btn.main.grow', { type: 'button' }, T('채팅하기'));
  talk.onclick = busy(talk, err, async () => { const t = await api('threads', { item: id }); go('#/chat/' + t.id); });
  show(d.title, false,
    d.photos.length ? h('div.shots', { tabIndex: d.photos.length > 1 ? 0 : -1, 'aria-label': T('사진 {0}장', d.photos.length) }, d.photos.map((p, k) => h('img', { src: '/photo/' + p + '.jpg', alt: T('{0} 사진 {1}', d.title, k + 1) }))) : null,
    d.photos.length > 1 ? h('p.sub', null, T('사진 {0}장. 옆으로 밀어 보세요.', d.photos.length)) : null,
    h('div.row', null, h('strong', { style: 'font-size:24px' }, money(d.price)), d.status ? h('span.tag', null, ST[d.status]) : null),
    h('p.sub', null, T(d.cat) + ', ' + T(d.area) + ', ' + ago(d.created)),
    d.hidden != null ? hiddenBox(d, id) : null,
    d.descr ? h('p.pre', null, d.descr) : h('p.sub', null, T('설명이 없습니다. 채팅으로 물어보세요.')),
    h('div.line', null, h('a', { href: '#/user/' + s.id }, s.name), h('p.sub', null, [T(s.area), T('이메일 확인됨'), T('거래 완료 {0}건', s.sold), s.reviews ? T('후기 {0}개 중 {1}개가 좋았어요', s.reviews, s.good) : T('아직 후기 없음')].join(', '))),
    d.others ? h('a.btn', { href: '#/bundle/' + s.id }, T('이 사람의 귀국 정리 물건 {0}개 더 보기', d.others)) : null,
    h('p.box', null, T('물건을 보기 전에는 돈을 보내지 마세요. 사람이 많은 역 근처에서 만나세요.')), err,
    d.mine ? h('div.act', null, h('a.btn.main.grow', { href: '#/edit/' + id }, T('글 고치기')), h('a.btn', { href: '#/mine' }, T('상태 바꾸기')))
      : [h('a', { href: '#/report/item/' + id, style: 'align-self:flex-start;padding:10px 0' }, T('신고하기')), h('div.act', null, like, d.status === 2 ? h('p.grow', { style: 'align-self:center' }, T('거래가 끝난 물건입니다.')) : talk)]);
}

// 사진은 올리기 전에 줄이고 다시 저장해 촬영 위치 정보가 남지 않게 합니다.
async function shrink(file) {
  let b;
  try { b = await createImageBitmap(file, { imageOrientation: 'from-image' }); } catch (e) { throw new Error(T('{0}: 열 수 없는 사진입니다. JPG나 PNG로 올려 주세요.'), file.name); }
  const k = Math.min(1, 1280 / Math.max(b.width, b.height)), c = h('canvas', { width: Math.max(1, Math.round(b.width * k)), height: Math.max(1, Math.round(b.height * k)) }), x = c.getContext('2d');
  x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(b, 0, 0, c.width, c.height);
  const out = await new Promise((r) => c.toBlob(r, 'image/jpeg', 0.84));
  if (!out) throw new Error(T('{0}: 사진을 바꾸지 못했습니다.', file.name));
  return out;
}
async function vPost(g, id) {
  const d = id ? await api('items/' + id) : { title: '', price: null, cat: '', area: C.me.area, descr: '', bundle: 0, photos: [] };
  if (g !== gen) return;
  if (id && !d.mine) return go('#/item/' + id);
  const photos = [...d.photos], thumbs = h('div.thumbs'), perr = errBox(), err = errBox();
  const draw = () => thumbs.replaceChildren(...photos.map((p, k) => h('div.thumb', null, h('img', { src: '/photo/' + p + '.jpg', alt: T('올린 사진 {0}', k + 1) }), h('button', { type: 'button', 'aria-label': T('사진 {0} 빼기', k + 1), onclick: () => { photos.splice(k, 1); draw(); } }, T('빼기')))));
  draw();
  const file = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true }), choose = h('button.btn', { type: 'button', onclick: () => file.click() }, T('사진 고르기')), save = h('button.btn.main.grow', { type: 'submit' }, id ? T('고친 내용 저장하기') : T('올리기'));
  file.onchange = async () => {
    perr.textContent = ''; save.disabled = choose.disabled = true; choose.textContent = T('올리는 중');
    for (const f of [...file.files]) {
      if (photos.length >= 10) { perr.textContent = T('사진은 10장까지 올릴 수 있습니다.'); break; }
      try { photos.push((await api('photos', await shrink(f), true)).id); draw(); } catch (e) { perr.textContent = e.message; }
    }
    file.value = ''; save.disabled = choose.disabled = false; choose.textContent = T('사진 더하기');
  };
  const title = h('input', { value: d.title, maxLength: 60, placeholder: T('예: 원목 책상과 의자') }), price = h('input', { inputMode: 'decimal', placeholder: '45', value: d.price ? String(d.price / 100) : '' });
  const cat = select([['', T('고르기')], ...C.cats], d.cat), area = select(C.areas, d.area), descr = h('textarea', { rows: 5, maxLength: 2000, value: d.descr, placeholder: T('크기, 상태, 받으러 올 수 있는 날') });
  const pf = field(T('가격 (€)'), price), free = check(T('무료로 나눕니다'), d.price === 0, { onchange: () => { pf.hidden = free.input.checked; } }), bundle = check(T('귀국 정리 묶음에 넣기'), d.bundle);
  pf.hidden = free.input.checked;
  const form = h('form.col', { noValidate: true }, h('div.row', null, choose, file, h('span.sub', null, T('10장까지. 촬영 위치 정보는 지우고 올립니다.'))), thumbs, perr, field(T('제목'), title), h('div.two', null, field(T('종류'), cat), field(T('동네'), area)), pf, free, field(T('설명'), descr), bundle,
    h('p.sub', null, T('정확한 주소와 전화번호는 쓰지 마세요. 약품, 술, 담배, 신분증은 올릴 수 없습니다.')), err, h('div.act', null, save));
  form.onsubmit = busy(save, err, async () => {
    const r = await api(id ? 'items/' + id : 'items', { title: title.value, price: price.value, free: free.input.checked, cat: cat.value, area: area.value, descr: descr.value, bundle: bundle.input.checked, photos });
    toast(id ? T('고친 내용을 저장했습니다.') : T('물건을 올렸습니다.')); go('#/item/' + r.id);
  });
  show(id ? T('글 고치기') : T('물건 올리기'), false, form);
}

async function vMine(g) {
  const d = await api('mine');
  if (g !== gen) return;
  const err = errBox(), body = h('div');
  let tab = vMine.tab || 0;
  const tabs = h('div.chips', { role: 'group', 'aria-label': T('보기') });
  const draw = () => {
    vMine.tab = tab;
    tabs.replaceChildren(...[...ST, T('찜')].map((n, k) => h('button.btn', { type: 'button', 'aria-pressed': String(tab === k), onclick: () => { tab = k; draw(); tabs.children[k].focus(); } }, n + ' ' + (k === 3 ? d.liked : d.items.filter((i) => i.status === k)).length)));
    const list = tab === 3 ? d.liked : d.items.filter((i) => i.status === tab);
    body.replaceChildren(list.length ? h('ul.cards', null, list.map((i) => card(i, tab === 3 ? null : tools(i)))) : h('p.sub', { style: 'padding:20px 0' }, tab === 3 ? T('찜한 물건이 없습니다.') : T('여기에 해당하는 물건이 없습니다.')));
  };
  const tools = (i) => h('div.row', { style: 'padding:10px 0 16px' }, i.hidden != null ? h('div', { style: 'width:100%' }, hiddenBox({ hidden: i.hidden, mine: true }, i.id)) : null, ST.map((n, k) => {
    if (k === i.status) return null;
    if (k === 2) return h('a.btn', { href: '#/done/' + i.id }, T('거래 완료하기'));
    const b = h('button.btn', { type: 'button' }, k ? T('예약 중으로 바꾸기') : T('판매 중으로 바꾸기'));
    b.onclick = busy(b, err, async () => { await api('items/' + i.id + '/status', { status: k }); i.status = k; toast(i.title + ': ' + n); const f = await api('mine'); d.sold = f.sold; d.sum = f.sum; sold(); draw(); });
    return b;
  }), h('a.btn', { href: '#/edit/' + i.id }, T('고치기')), twice(T('지우기'), T('한 번 더 누르면 지웁니다'), async () => { await api('items/' + i.id + '/delete', {}); d.items = d.items.filter((x) => x !== i); toast(T('지웠습니다.')); draw(); }, err), i.chats ? h('span.sub', null, T('채팅 {0}개', i.chats)) : null);
  const total = h('p'), sold = () => { total.textContent = T('{0}건, {1}', d.sold, d.sum ? money(d.sum) : '0 €'); };
  sold(); draw();
  show(T('내 거래'), false, d.review.length ? h('div.line.col', null, h('h2', { style: 'margin:0' }, T('후기를 써 주세요')), d.review.map((r) => h('div.between', null, h('span', null, r.title, h('br'), h('span.sub', null, who(r.name))), h('a.btn', { href: '#/review/' + r.id }, T('후기 쓰기'))))) : null, tabs, err, body, h('div.box', null, h('h2', null, T('올해 거래 완료')), total));
}

// 거래 완료와 후기
async function vDone(g, id) {
  const d = await api('items/' + id + '/partners');
  if (g !== gen) return;
  const err = errBox(), b = h('button.btn.main', { type: 'submit' }, T('거래 완료하기'));
  const radio = (v, label, on) => h('label.ck', null, h('input', { type: 'radio', name: 'who', value: v, checked: on }), label);
  const form = h('form.col', null, h('fieldset', null, h('legend', null, T('누구와 거래했나요?')), d.users.map((u) => radio(u.id, u.name, false)), radio('', T('이 목록에 없는 사람'), !d.users.length)),
    h('p.sub', null, T('고른 사람과 서로 후기를 쓸 수 있습니다. 후기를 쓴 뒤에는 거래 완료를 되돌릴 수 없습니다.')), err, b);
  form.onsubmit = busy(b, err, async () => {
    const r = [...form.querySelectorAll('input')].find((x) => x.checked);
    if (!r) throw new Error(T('거래한 사람을 골라 주세요.'));
    await api('items/' + id + '/status', { status: 2, buyer: r.value ? +r.value : null });
    toast(T('거래를 완료했습니다.')); go(r.value ? '#/review/' + id : '#/mine');
  });
  show(T('거래 완료'), false, h('p', null, d.title), form);
}
async function vReview(g, id) {
  const d = await api('items/' + id + '/review');
  if (g !== gen) return;
  const err = errBox(), b = h('button.btn.main', { type: 'submit' }, T('후기 남기기')), t = h('textarea', { rows: 4, maxLength: 500, placeholder: T('약속을 잘 지켰는지, 물건이 설명과 같았는지') });
  const form = h('form.col', null, h('fieldset', null, h('legend', null, T('거래가 어땠나요?')), [3, 2, 1].map((s) => h('label.ck', null, h('input', { type: 'radio', name: 'score', value: s }), SCORE[s]))), field(T('후기 (쓰지 않아도 됩니다)'), t),
    h('p.sub', null, T('두 사람이 모두 쓰거나 14일이 지나면 공개됩니다. 남긴 뒤에는 고칠 수 없습니다.')), err, b);
  form.onsubmit = busy(b, err, async () => { const r = [...form.querySelectorAll('input')].find((x) => x.checked); await api('items/' + id + '/review', { score: r ? +r.value : 0, text: t.value }); toast(T('후기를 남겼습니다.')); go('#/mine'); });
  show(T('후기 쓰기'), false, h('p', null, who(d.name), h('br'), h('span.sub', null, d.title)), form);
}

// 채팅
async function vChats(g) {
  const list = h('ul.cards'), note = h('p.sub', { role: 'status' });
  show(T('채팅'), false, note, list);
  const load = async () => {
    const d = await api('threads');
    if (g !== gen) return;
    note.textContent = d.threads.length ? '' : T('아직 대화가 없습니다. 물건 화면에서 채팅하기를 누르면 시작됩니다.');
    list.replaceChildren(...d.threads.map((t) => h('li', null, h('a.card', { href: '#/chat/' + t.id }, pic(t.photo), h('span.grow', null, h('span.between', null, h('strong', null, who(t.name)), h('span.sub', null, ago(t.at))), h('span.sub', { style: 'display:block' }, t.title), h('span', { style: 'display:block' }, (t.sys ? T(t.last) : t.last).slice(0, 60)), t.unread ? h('span.n', null, T('새 메시지 {0}개', t.unread)) : null)))));
  };
  await load(); poll(g, load, 5000);
}
function poll(g, fn, ms) {
  setTimeout(async () => { if (g !== gen) return; if (!document.hidden) { try { await fn(); } catch (e) { /* 다음 차례에 다시 시도 */ } } poll(g, fn, ms); }, ms);
}
async function vChat(g, id) {
  const rev = h('a.btn.main', { href: '#/chats', hidden: true }, T('후기 쓰기')), box = h('div.msgs', { role: 'log', 'aria-label': T('대화') }), meet = h('div'), err = errBox(), stop = h('p.sub'), foot = h('div');
  let last = 0, sig = '', d = null, running = null;
  const input = h('textarea', { rows: 1, maxLength: 1000, 'aria-label': T('메시지'), placeholder: T('메시지') }), send = h('button.btn.main', { type: 'submit' }, T('보내기'));
  async function pull() {
    const n = await api('threads/' + id + '?after=' + last);
    if (g !== gen) return;
    const first = !d, end = innerHeight + scrollY > document.documentElement.scrollHeight - 160;
    d = n;
    for (const m of d.messages) if (m.id > last) { last = m.id; box.append(h(m.mine ? 'div.m.me' : 'div.m', null, m.sys ? T(m.text) : m.text, h('small', null, new Date(m.at * 1000).toLocaleTimeString(LOC, { hour: 'numeric', minute: '2-digit' })))); }
    const s = JSON.stringify([d.meet, d.shut, d.review]);
    if (s !== sig) { sig = s; drawMeet(); rev.hidden = !d.review; form.hidden = !!d.shut; stop.textContent = d.shut && T(d.shut); }
    if (d.messages.length && !first) { if (end) scrollTo(0, document.documentElement.scrollHeight); if (d.messages.some((m) => !m.mine)) refresh(); }
  }
  // 겹쳐 불러와 같은 메시지가 두 번 나오지 않게 합니다.
  const sync = () => (running = (running || Promise.resolve()).catch(() => {}).then(pull));
  const act = (label, cls, body) => { const b = h('button.btn' + cls, { type: 'button' }, label); b.onclick = busy(b, err, async () => { try { await api('threads/' + id + '/meet', body()); } finally { await sync(); } }); return b; };
  function drawMeet(open) {
    const m = d.meet;
    if (d.shut) return meet.replaceChildren();
    if (open || !m) {
      const at = h('input', { type: 'datetime-local', value: m ? m.at : '' }), place = h('input', { maxLength: 80, placeholder: T('예: 뒤플렉스역 1번 출구'), value: m ? m.place : '' });
      return meet.replaceChildren(h('details.line', { open: !!open }, h('summary', { style: 'min-height:24px;cursor:pointer;font-weight:600' }, T('만날 약속 정하기')), h('div.col', { style: 'margin-top:12px' }, field(T('날짜와 시간 (파리 시간)'), at), field(T('만날 곳'), place), act(T('약속 제안하기'), '.main', () => ({ do: 'ask', at: at.value, place: place.value })))));
    }
    const change = h('button.btn', { type: 'button', onclick: () => drawMeet(true) }, T('바꾸기'));
    meet.replaceChildren(h('section.line.col', { 'aria-live': 'polite' }, h('h2', { style: 'margin:0' }, m.ok ? T('약속을 확정했습니다') : m.mine ? T('상대가 확인하기를 기다립니다') : T('약속 제안이 왔습니다')), h('p', null, when(m.at), h('br'), m.place),
      h('div.row', null, !m.ok && !m.mine ? act(T('이 약속으로 확정하기'), '.main', () => ({ do: 'ok', at: m.at, place: m.place })) : null, change, twice(T('약속 취소'), T('한 번 더 누르면 취소합니다'), async () => { await api('threads/' + id + '/meet', { do: 'no' }); await sync(); }, err))));
  }
  const form = h('form.row', { style: 'flex-wrap:nowrap;width:100%', onsubmit: busy(send, err, async () => { const t = input.value; if (!t.trim()) return; await api('threads/' + id + '/messages', { text: t }); input.value = ''; await sync(); scrollTo(0, document.documentElement.scrollHeight); input.focus(); }) }, h('div.grow', null, input), send);
  input.onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && matchMedia('(pointer:fine)').matches) { e.preventDefault(); form.requestSubmit(); } };
  await sync();
  if (g !== gen) return;
  const i = d.item;
  rev.href = '#/review/' + i.id;
  foot.className = 'act'; foot.append(h('div.col.grow', { style: 'gap:6px' }, err, stop, form));
  const inner = [pic(i.photo), h('span', null, h('span.t', null, i.title), i.removed ? h('span.sub', null, T('지워진 물건입니다')) : h('span', null, h('b', null, money(i.price)), h('span.tag', null, ST[i.status])))];
  show(who(d.other.name), false, i.removed ? h('div.card', null, inner) : h('a.card', { href: '#/item/' + i.id }, inner), rev, meet, box, d.other.gone ? null : h('a', { href: '#/report/user/' + d.other.id, style: 'padding:10px 0;align-self:flex-start' }, T('신고하거나 차단하기')), foot);
  if (box.children.length) scrollTo(0, document.documentElement.scrollHeight);
  refresh(); poll(g, sync, 3000);
}

// 회원
async function vUser(g, id) {
  const d = await api('users/' + id);
  if (g !== gen) return;
  const err = errBox(), b = h('button.btn', { type: 'button' }, d.blocked ? T('차단 풀기') : T('차단하기'));
  b.onclick = busy(b, err, async () => { await api('users/' + id + '/block', { on: !d.blocked }); d.blocked = !d.blocked; b.textContent = d.blocked ? T('차단 풀기') : T('차단하기'); toast(d.blocked ? T('차단했습니다. 서로의 글이 보이지 않습니다.') : T('차단을 풀었습니다.')); });
  show(d.name, false, h('p', null, T(d.area) + ', ' + d.langs.join(', ')), h('div.line', null, h('h2', null, T('확인된 정보')), h('p', null, T('이메일을 확인했습니다.')), h('p', null, T('신분증은 확인하지 않습니다. 만날 때 직접 살펴보세요.'))),
    h('section', null, h('h2', null, T('거래 후기 {0}개', d.reviews)), d.list.length ? h('ul.cards', null, d.list.map((r) => h('li', { style: 'padding:12px 0;border-bottom:1px solid var(--line)' }, h('div.between', null, h('strong', null, SCORE[r.score]), h('span.sub', null, ago(r.created))), r.text ? h('p.pre', null, r.text) : null, h('p.sub', null, T(r.sold ? '{0} (구매)' : '{0} (판매)', who(r.name)) + ', ' + r.title), r.hidden != null ? hiddenBox({ hidden: r.hidden, mine: true }, 'review/' + r.id) : r.mine ? null : h('a', { href: '#/report/review/' + r.id, style: 'display:inline-block;padding:10px 0;font-size:14px' }, T('후기 신고하기'))))) : h('p.sub', null, T('아직 공개된 후기가 없습니다.'))),
    h('p', null, T('거래 완료 {0}건', d.sold) + ', ' + T('{0} 가입', new Date(d.since * 1000).toLocaleDateString(LOC))), h('a.btn', { href: '#/bundle/' + id }, T('귀국 정리 물건 보기')), d.mine ? null : h('div.row', null, b, h('a.btn', { href: '#/report/user/' + id }, T('신고하기'))), err);
}
function vReport(g, kind, id) {
  const err = errBox(), send = h('button.btn.main.grow', { type: 'submit' }, T('신고 보내기')), more = h('textarea', { rows: 4, maxLength: 2000 }), block = check(T('이 사람의 글과 채팅 보지 않기'), true);
  const form = h('form.col', null, h('fieldset', null, h('legend', null, T('어떤 문제인가요?')), C.reasons.map((r, k) => h('label.ck', null, h('input', { type: 'radio', name: 'why', value: r, checked: !k }), T(r)))), field(T('자세한 내용'), more), block, h('p.sub', null, T('신고한 사람의 이름은 상대에게 알리지 않습니다. 확인에 필요하면 운영자가 이 사람과 나눈 대화를 볼 수 있습니다.')), err, h('div.act', null, send));
  form.onsubmit = busy(send, err, async () => {
    await api('report', { [kind]: id, reason: form.elements.why.value, text: more.value, block: block.input.checked });
    show(T('신고를 받았습니다'), false, h('p', null, T('운영자가 내용을 확인합니다. 처리했는지는 계정 화면에서 볼 수 있습니다. 이미 돈을 보냈다면 은행에 먼저 연락하세요.')), h('a.btn.main', { href: '#/' }, T('목록으로 돌아가기')));
  });
  show(T('신고하기'), false, form);
}
function person(v) {
  const name = h('input', { value: v.name, maxLength: 20, placeholder: T('실명이 아니어도 됩니다') }), area = select([['', T('고르기')], ...C.areas], v.area), langs = C.langs.map((l) => check(l, v.langs.includes(l)));
  return { el: [field(T('보일 이름'), name), field(T('동네'), area), h('fieldset', null, h('legend', null, T('읽을 수 있는 언어')), h('div.row', null, langs))], get: () => ({ name: name.value, area: area.value, langs: C.langs.filter((l, k) => langs[k].input.checked) }) };
}
async function entered(msg) { await refresh(); const to = want || '#/'; want = ''; toast(msg); go(to); }
function vLogin() {
  const err = errBox(), btn = h('button.btn.main', { type: 'submit' }, T('로그인 번호 받기')), mail = h('input', { type: 'email', autocomplete: 'email', placeholder: 'name@example.com' });
  const form = h('form.col', { noValidate: true }, field(T('이메일'), mail), err, btn);
  form.onsubmit = busy(btn, err, async () => { const r = await api('code', { email: mail.value }); step2(mail.value, r.dev_code); });
  show(T('로그인 또는 가입'), false, h('p.sub', null, T('물건은 가입하지 않아도 볼 수 있습니다. 채팅과 글쓰기는 가입한 뒤에 할 수 있습니다.')), form, h('p.sub', null, T('비밀번호는 만들지 않습니다. 처음이면 가입, 이미 회원이면 로그인으로 이어집니다.')));
  function step2(email, dev) {
    const e2 = errBox(), b2 = h('button.btn.main', { type: 'submit' }, T('확인하기')), code = h('input', { inputMode: 'numeric', autocomplete: 'one-time-code', maxLength: 6, style: 'font-size:24px;letter-spacing:8px' });
    const f2 = h('form.col', { noValidate: true }, field(T('6자리 번호'), code), e2, b2);
    f2.onsubmit = busy(b2, e2, async () => { const r = await api('login', { email, code: code.value }); if (r.new) { joinInfo = { email, token: r.token }; go('#/join'); } else await entered(T('로그인했습니다.')); });
    show(T('번호를 넣어 주세요'), false, dev ? h('div.box', null, h('strong', null, T('시험용: 번호는 {0}입니다', dev)), h('p.sub', null, T('메일 발송을 연결하기 전이라 메일 대신 여기에 보여 줍니다.'))) : h('p', null, T('{0}로 보냈습니다.', email)), f2, h('button.btn', { type: 'button', onclick: vLogin }, T('이메일 다시 넣기')));
    code.focus();
  }
}
function vJoin() {
  if (!joinInfo) return go('#/login');
  const p = person({ name: '', area: '', langs: ['한국어'] }), err = errBox(), b = h('button.btn.main', { type: 'submit' }, T('가입 마치기')), left = h('p.sub', { role: 'status' });
  const ck = [T('18세 이상입니다 (필수)'), T('이용 약관에 동의합니다 (필수)'), T('개인정보 안내를 읽었습니다 (필수)')].map((t) => check(t, false, { onchange: count }));
  function count() { const n = ck.filter((c) => !c.input.checked).length; left.textContent = n ? T('필수 항목 {0}개를 확인해 주세요.', n) : T('모두 확인했습니다.'); }
  count();
  const form = h('form.col', { noValidate: true }, p.el, h('div', null, ck), h('p.sub', null, T('시험판이라 약관과 개인정보 안내는 아직 초안도 없습니다. 출시 전에 써야 합니다.')), left, err, b);
  form.onsubmit = busy(b, err, async () => { const [adult, terms, privacy] = ck.map((c) => c.input.checked); await api('join', { ...joinInfo, ...p.get(), adult, terms, privacy }); joinInfo = null; await entered(T('가입했습니다.')); });
  show(T('프로필 만들기'), false, form);
}
async function vAccount(g) {
  const [bl, sent] = await Promise.all([api('blocks'), api('sent')]);
  if (g !== gen) return;
  const p = person(C.me), err = errBox(), e2 = errBox(), b = h('button.btn.main', { type: 'submit' }, T('저장하기')), out = h('button.btn', { type: 'button' }, T('로그아웃')), list = h('div');
  const form = h('form.col', { noValidate: true }, p.el, err, b);
  form.onsubmit = busy(b, err, async () => { await api('profile', p.get()); await refresh(); toast(T('저장했습니다.')); });
  out.onclick = busy(out, e2, async () => { await api('logout', {}); await refresh(); toast(T('로그아웃했습니다.')); go('#/'); });
  const draw = () => list.replaceChildren(...(bl.users.length ? bl.users.map((u) => { const x = h('button.btn', { type: 'button' }, T('차단 풀기')); x.onclick = busy(x, e2, async () => { await api('users/' + u.id + '/block', { on: false }); bl.users = bl.users.filter((y) => y !== u); draw(); }); return h('div.between', { style: 'padding:6px 0' }, u.name, x); }) : [h('p.sub', null, T('차단한 회원이 없습니다.'))]));
  draw();
  show(T('계정'), false, h('p.sub', null, T('로그인 이메일: {0}', C.me.email)), form, h('section', null, h('h2', null, T('차단한 회원')), list), sent.reports.length ? h('section', null, h('h2', null, T('내가 보낸 신고와 이의')), h('ul.cards', null, sent.reports.map((r) => h('li', { style: 'padding:10px 0;border-bottom:1px solid var(--line)' }, h('div.between', null, h('span', null, T(r.reason)), h('span.tag', null, r.done ? T('확인 완료') : T('확인 중'))), h('p.sub', null, (r.title ? r.title + ', ' : '') + ago(r.at)), r.answer ? h('p.pre', null, T('답변: {0}', r.answer)) : null)))) : null, h('section.col', null, h('h2', { style: 'margin:0' }, T('내 정보')), h('div.row', null, h('a.btn', { href: '/api/export', download: 'my-data.json' }, T('내 정보 내려받기')), out)),
    h('section.line.col', null, h('h2', { style: 'margin:0' }, T('탈퇴')), h('p.sub', null, T('올린 물건과 사진, 이메일과 이름이 바로 지워지고 되돌릴 수 없습니다. 이미 보낸 메시지와 거래 후기는 이름 없이 남고, 의사 후기는 모두 지워집니다.')), h('div', null, twice(T('탈퇴하기'), T('한 번 더 누르면 탈퇴합니다'), async () => { await api('leave', {}); await refresh(); show(T('탈퇴했습니다'), false, h('p', null, T('가입하지 않아도 물건은 계속 볼 수 있습니다.')), h('a.btn.main', { href: '#/' }, T('목록으로 가기'))); }, e2))), e2);
}

function vAppeal(g, kind, id) {
  const err = errBox(), b = h('button.btn.main', { type: 'submit' }, T('이의 보내기')), why = h('textarea', { rows: 5, maxLength: 2000 });
  const form = h('form.col', null, field(T('조치가 잘못되었다고 생각하는 이유'), why), err, b);
  form.onsubmit = busy(b, err, async () => { await api('appeal', { ...(kind ? { [kind]: id } : {}), text: why.value }); show(T('이의를 받았습니다'), false, h('p', null, T('운영자가 다시 확인합니다. 답변은 계정 화면에서 볼 수 있습니다.')), h('a.btn.main', { href: '#/account' }, T('계정으로 가기'))); });
  show(T('이의 제기'), false, form);
}

// 다녀온 의사. 후기는 정해진 항목에서 고르고, 누가 썼는지는 어디에도 보이지 않습니다.
const FD = { spec: '', area: '', talk: '' };
const SEARCH = 'https://martinhsohn-hash.github.io/Paris_Doctor/';
const out = (href, text, cls) => h('a' + (cls || ''), { href, target: '_blank', rel: 'noopener noreferrer' }, text);
const half = (w) => { const [y, n] = w.split('-'); return w === '0' ? T('그보다 전') : n === '1' ? T('{0}년 상반기', y) : T('{0}년 하반기', y); };
const range = (f) => (f[0] === f[1] ? cash(f[0]) : cash(f[0]) + ' ~ ' + cash(f[1]));
const cash = (c) => (c ? money(c) : '0 €');
const docFacts = (d) => [h('span.sub', { style: 'display:block' }, [T(d.spec), T(d.area), d.sector === C.doc.sectors[4] ? null : T(d.sector)].filter(Boolean).join(', ')),
  h('span', { style: 'display:block' }, d.visits ? T('다녀온 사람 {0}명, 다시 가겠다 {1}명', d.visits, d.yes) : T('다녀온 사람은 아직 없고, 예약 페이지만 확인됨')),
  d.talks.length ? h('span', { style: 'display:block' }, T('진료 언어: {0}', d.talks.map((x) => T(x)).join(', '))) : null,
  d.fee ? h('span', { style: 'display:block' }, d.paid ? T('첫 진료에 낸 돈: {0}', range(d.fee)) : T('페이지에 적힌 금액: {0}', range(d.fee))) : null];
async function vDocs(g) {
  const list = h('ul.cards'), note = h('p.sub', { role: 'status' }), none = h('div.box.col', { hidden: true });
  let turn = 0;
  const load = async () => {
    const t = ++turn, p = new URLSearchParams(Object.entries(FD).filter((x) => x[1]));
    try {
      const d = await api('doctors?' + p);
      if (t !== turn || g !== gen) return;
      note.textContent = d.doctors.length ? T('{0}명. 다시 가겠다는 사람이 많은 순서입니다.', d.doctors.length) : '';
      none.hidden = !!d.doctors.length;
      none.replaceChildren(h('p', null, d.all ? T('이 조건으로 등록된 의사가 아직 없습니다.') : T('아직 등록된 의사가 없습니다. 다녀온 의사를 처음으로 알려 주세요.')));
      list.replaceChildren(...d.doctors.map((x) => h('li', null, h('a.card', { href: '#/doctor/' + x.id }, h('span', null, h('strong', null, x.name), docFacts(x))))));
    } catch (e) { if (t === turn) note.textContent = e.message; }
  };
  const sel = (k, label, all, opts) => field(label, select([['', all], ...opts], FD[k], { onchange: (e) => { FD[k] = e.target.value; load(); } }));
  show(T('한국인과 일본인이 다녀온 의사'), false, h('p.sub', null, T('회원이 직접 확인한 닥터립 예약 페이지로 바로 갑니다. 후기는 이름 없이 보입니다.')),
    sel('spec', T('진료 과목'), T('모든 과'), C.doc.specs), h('div.two', null, sel('area', T('동네'), T('모든 동네'), C.areas), sel('talk', T('진료 언어'), T('모든 언어'), C.doc.talks)),
    h('a.btn.main', { href: '#/doctor/new' }, T('의사 등록하고 후기 쓰기')), note, list, none, h('p.sub', null, T('찾는 의사가 없나요?'), ' ', out(SEARCH, T('조건을 골라 닥터립에서 찾기'))));
  await load();
}
// 후기 한 개. 쓰는 화면의 미리보기에도 같은 모양을 씁니다.
function visitBox(v) {
  const bad = v.kind === 'visit' ? v.points.filter((x) => C.doc.bad.includes(x)) : [], good = v.kind === 'visit' ? v.points.filter((x) => !bad.includes(x)) : [];
  const line = (k, x) => (x ? h('p', null, h('span.sub', null, k + ': '), x) : null);
  if (v.kind === 'page') return [h('strong', null, T('예약 페이지만 확인')), line(T('적힌 금액'), v.fee == null ? '' : cash(v.fee)), line(T('새 환자'), v.newp && T(v.newp))];
  return [h('div.between', null, h('strong', null, v.again === C.doc.again[0] ? T('다시 가겠어요') : v.again === C.doc.again[2] ? T('다시 가지 않겠어요') : v.again ? T('다시 갈지 모르겠어요') : T('다녀왔어요')), v.when ? h('span.sub', null, half(v.when)) : null),
    line(T('방문'), [v.type && T(v.type), v.fee == null ? '' : T('{0} 냄', cash(v.fee))].filter(Boolean).join(', ')), line(T('진료 언어'), v.talks.map((x) => T(x)).join(', ')), line(T('예약까지'), v.wait && T(v.wait)),
    line(T('좋았던 점'), good.map((x) => T(x)).join(', ')), line(T('알아 둘 점'), bad.map((x) => T(x)).join(', ')), v.text ? h('p.pre', null, v.text) : null];
}
async function vDoc(g, id) {
  const d = await api('doctors/' + id);
  if (g !== gen) return;
  const err = errBox(), mine = (k) => d.list.some((v) => v.mine && v.kind === k);
  const row = (v) => h('li', { style: 'padding:14px 0;border-bottom:1px solid var(--line)' }, h('div.col', { style: 'gap:4px' }, v.mine ? h('span', null, h('span.tag', null, T('내가 쓴 글'))) : null, visitBox(v)),
    v.hidden != null ? h('div.line.warn', { style: 'margin-top:10px' }, h('strong', null, T('운영자가 이 글을 숨겼습니다')), h('p.pre', null, T('이유: {0}', v.hidden))) : null,
    h('div.row', { style: 'margin-top:8px' }, !v.mine ? h('a', { href: '#/doctor/' + id + '/note/' + v.id, style: 'padding:10px 0;font-size:14px' }, T('후기 신고하기')) : [v.hidden == null ? h('a.btn', { href: '#/doctor/' + id + '/' + v.kind }, T('고치기')) : h('a.btn', { href: '#/doctor/' + id + '/note/' + v.id }, T('이의 제기하기')),
      twice(T('지우기'), T('한 번 더 누르면 지웁니다'), async () => { const r = await api('visits/' + v.id + '/delete', {}); toast(T('지웠습니다.')); go(r.left ? '#/doctor/' + id : '#/doctors'); }, err)]));
  show(d.name, false, h('div', null, docFacts(d)), out(d.url, T('닥터립 예약 페이지 열기'), '.btn.main'), h('p.sub', null, T('예약하기 전에 이름과 주소, 진료비를 다시 확인하세요. 후기는 개인의 경험이며 의학적 평가가 아닙니다.')),
    h('div.row', null, mine('visit') ? null : h('a.btn', { href: '#/doctor/' + id + '/visit' }, T('다녀온 후기 쓰기')), mine('page') || mine('visit') ? null : h('a.btn', { href: '#/doctor/' + id + '/page' }, T('예약 페이지만 확인했어요'))), err,
    h('section', null, h('h2', null, T('후기 {0}개', d.list.length)), h('ul.cards', null, d.list.map(row))), h('a', { href: '#/doctor/' + id + '/note', style: 'padding:10px 0;align-self:flex-start' }, T('정보가 틀렸나요?')));
}
let docSeq = 0;
// 고르기식 후기. 고를 때마다 아래 미리보기가 바뀝니다.
function visitForm(kind, old) {
  const D = C.doc, v = old || {}, n = ++docSeq, see = h('div.box.col', { style: 'gap:4px', 'aria-live': 'polite' });
  const one = (key, label, opts, name) => { const el = h('fieldset', null, h('legend', null, label), h('div.picks', null, opts.map((o) => h('label.ck', null, h('input', { type: 'radio', name: key + n, value: o, checked: v[key] === o }), name ? name(o) : T(o))))); el.get = () => (el.querySelector('input:checked') || { value: '' }).value; return el; };
  const some = (key, label, opts) => { const el = h('fieldset', null, h('legend', null, label), h('div.picks', null, opts.map((o) => h('label.ck', null, h('input', { type: 'checkbox', value: o, checked: (v[key] || []).includes(o) }), T(o))))); el.get = () => [...el.querySelectorAll('input:checked')].map((x) => x.value); return el; };
  const fee = h('input', { inputMode: 'decimal', maxLength: 10, placeholder: T('예: 60'), value: v.fee == null ? '' : String(v.fee / 100) });
  let parts, get, agree = null;
  if (kind === 'page') {
    const newp = one('newp', T('새 환자를 받는다고 적혀 있나요?'), D.newp);
    parts = [field(T('페이지에 적힌 첫 진료 금액 (€, 없으면 비워 두세요)'), fee), newp]; get = () => ({ kind, fee: fee.value, newp: newp.get() });
  } else {
    const type = one('type', T('1. 어떤 방문이었나요?'), D.types), when = one('when', T('2. 언제 다녀왔나요?'), D.halves, half), talks = some('talks', T('3. 어떤 말로 진료받았나요? (여러 개 가능)'), D.talks), wait = one('wait', T('4. 예약까지 얼마나 걸렸나요?'), D.waits);
    const good = some('points', T('6. 좋았던 점 (여러 개 가능)'), D.good), bad = some('points', T('7. 알아 둘 점 (여러 개 가능)'), D.bad), again = one('again', T('8. 다시 가겠어요?'), D.again);
    const t = h('textarea', { rows: 3, maxLength: 200, value: v.text || '' });
    // 누르면 문장 틀이 들어가고 빈칸만 채우면 됩니다.
    const tpl = [T('예약할 때 고른 항목: ___'), T('접수 방법: ___'), T('가져간 것: ___'), T('찾아가는 길: ___')];
    const chips = h('div.row', null, tpl.map((x) => h('button.btn', { type: 'button', onclick: () => { const s = (t.value && !t.value.endsWith('\n') ? t.value + '\n' : t.value) + x; if (s.length > 200) return toast(T('한마디는 200자까지 쓸 수 있습니다.')); t.value = s; const k = s.lastIndexOf('___'); t.focus(); t.setSelectionRange(k, k + 3); draw(); } }, x)));
    agree = check(T('건강과 관련된 정보가 될 수 있다는 것을 알고, 이름 없이 공개하는 데 동의합니다. 언제든 지울 수 있습니다.'), false);
    parts = [type, when, talks, wait, field(T('5. 실제로 낸 돈 (€, 선택)'), fee, T('보험에서 돌려받기 전에 진료실에서 낸 금액입니다.')), good, bad, again,
      h('div.col', { style: 'gap:8px' }, field(T('9. 한마디 (선택)'), t, T('병명, 증상, 약 이름, 본인이나 가족의 이름은 쓰지 마세요.')), h('p.sub', null, T('문장 틀을 누르고 빈칸을 채워도 됩니다.')), chips)];
    get = () => ({ kind, fee: fee.value, type: type.get(), when: when.get(), talks: talks.get(), wait: wait.get(), points: [...good.get(), ...bad.get()], again: again.get(), text: t.value });
  }
  const el = h('div.col', { style: 'gap:20px' }, parts, h('section', null, h('h2', null, T('이렇게 보입니다')), see), agree);
  const draw = () => { const x = get(), f = /^\d{1,6}([.,]\d{1,2})?$/.test(x.fee.trim()) ? Math.round(+x.fee.trim().replace(',', '.') * 100) : null; see.replaceChildren(...visitBox({ ...x, fee: f }).flat(9).filter(Boolean)); };
  el.addEventListener('input', draw); draw();
  return { el, get: () => { const x = get(); if (/___/.test(x.text || '')) throw new Error(T('문장의 빈칸(___)을 채우거나 지워 주세요.')); return { ...x, agree: !!(agree && agree.input.checked) }; } };
}
async function vVisit(g, id, kind) {
  const d = await api('doctors/' + id);
  if (g !== gen) return;
  const err = errBox(), b = h('button.btn.main.grow', { type: 'submit' }, T('저장하기')), v = visitForm(kind, d.list.find((x) => x.mine && x.kind === kind));
  const form = h('form.col', { noValidate: true }, v.el, err, h('div.act', null, b));
  form.onsubmit = busy(b, err, async () => { await api('doctors/' + id + '/visit', v.get()); toast(T('저장했습니다.')); go('#/doctor/' + id); });
  show(kind === 'page' ? T('예약 페이지 확인') : T('다녀온 후기'), false, h('p', null, d.name, h('br'), h('span.sub', null, T(d.spec) + ', ' + T(d.area))), form);
}
function vDocNew(g) {
  const err = errBox(), b = h('button.btn.main', { type: 'submit' }, T('다음')), url = h('textarea', { rows: 3, maxLength: 3000, placeholder: 'https://www.doctolib.fr/...' });
  const form = h('form.col', { noValidate: true }, field(T('닥터립 의사 페이지의 주소'), url, T('의사 페이지에서 공유나 주소 복사를 눌러 붙여 넣으세요. 앞뒤에 다른 글이 있어도 됩니다.')), err, b);
  form.onsubmit = busy(b, err, async () => { const r = await api('doctors/find', { url: url.value }); if (g !== gen) return; if (r.id) { toast(T('이미 등록된 의사입니다. 후기를 더해 주세요.')); go('#/doctor/' + r.id); } else step2(r); });
  show(T('의사 등록하기'), false, form, h('p.sub', null, T('주소를 모르면 먼저 의사를 찾으세요.'), ' ', out(SEARCH, T('조건을 골라 닥터립에서 찾기'))));
  function step2(r) {
    const e2 = errBox(), b2 = h('button.btn.main.grow', { type: 'submit' }, T('등록하기')), name = h('input', { value: r.name, maxLength: 80 }), pickOne = [['', T('고르기')]];
    const spec = select([...pickOne, ...C.doc.specs], r.spec), area = select([...pickOne, ...C.areas], ''), sector = select(C.doc.sectors, C.doc.sectors[4]), seen = check(T('이 페이지를 열어 의사 이름이 맞는지 확인했습니다.'), false), slot = h('div');
    let v, kind = 'visit';
    const tabs = h('div.row', { role: 'group', 'aria-label': T('직접 다녀왔나요?') });
    const draw = () => { v = visitForm(kind); slot.replaceChildren(v.el); tabs.replaceChildren(...[['visit', T('네, 다녀왔어요')], ['page', T('아니요, 페이지만 봤어요')]].map(([k, t], i) => h('button.btn', { type: 'button', 'aria-pressed': String(k === kind), onclick: () => { if (k === kind) return; kind = k; draw(); tabs.children[i].focus(); } }, t))); };
    draw();
    const f2 = h('form.col', { noValidate: true, style: 'gap:20px' }, h('p', null, out(r.url, T('이 예약 페이지 열어 보기'))), seen, field(T('의사 이름'), name, T('주소에서 가져왔습니다. 페이지와 다르면 고쳐 주세요.')), h('div.two', null, field(T('진료 과목'), spec), field(T('동네'), area)), field(T('섹터 (페이지의 Conventionné 칸)'), sector),
      h('div.col', { style: 'gap:8px' }, h('h2', { style: 'margin:0' }, T('직접 다녀왔나요?')), tabs), slot, e2, h('div.act', null, b2));
    f2.onsubmit = busy(b2, e2, async () => { const x = await api('doctors', { url: r.url, name: name.value, spec: spec.value, area: area.value, sector: sector.value, seen: seen.input.checked, ...v.get() }); toast(T('의사를 등록했습니다.')); go('#/doctor/' + x.id); });
    show(T('의사 확인하기'), false, f2);
  }
}
async function vDocNote(g, id, vid) {
  const d = await api('doctors/' + id), v = vid && d.list.find((x) => x.id === vid);
  if (g !== gen) return;
  const appeal = v && v.mine, err = errBox(), b = h('button.btn.main.grow', { type: 'submit' }, T('보내기')), more = h('textarea', { rows: 4, maxLength: 1000 });
  const form = h('form.col', null, h('p', null, d.name), v ? h('div.box.col', { style: 'gap:4px' }, visitBox(v)) : null, appeal ? null : h('fieldset', null, h('legend', null, T('어떤 문제인가요?')), C.doc.reasons.map((r, k) => h('label.ck', null, h('input', { type: 'radio', name: 'why', value: r, checked: !k }), T(r)))),
    field(T('자세한 내용'), more, T('병명 같은 건강 정보는 쓰지 마세요.')), err, h('div.act', null, b));
  form.onsubmit = busy(b, err, async () => { await api('doctors/' + id + '/note', { visit: vid, reason: appeal ? undefined : form.elements.why.value, text: more.value }); toast(T('운영자에게 보냈습니다.')); go('#/doctor/' + id); });
  show(appeal ? T('이의 제기') : v ? T('후기 신고하기') : T('정보 고치기 요청'), false, form);
}

// 운영자
async function aDocs(g) {
  const d = await api('admin/doctors');
  if (g !== gen) return;
  const err = errBox();
  const row = (n) => {
    const acts = [['none', '조치하지 않음'], ...(n.visit ? [n.visit.hidden ? ['undo', '후기를 다시 보이게 하기'] : ['visit', '이 후기 숨기기']] : []), ...(n.gone ? [] : [['doctor', '이 의사를 목록에서 숨기기']])];
    const act = select(acts, 'none'), why = h('input', { maxLength: 500 }), b = h('button.btn', { type: 'button' }, '처리하기');
    b.onclick = busy(b, err, async () => { await api('admin/docnotes/' + n.id, { do: act.value, reason: why.value }); await refresh(); toast('처리했습니다.'); route(); });
    return li(h('div.col', null, h('strong', null, n.reason), h('p', null, out(n.url, n.name), h('span.sub', null, ', ' + ago(n.at))), n.text ? h('p.pre', null, n.text) : null, n.visit ? h('div.box.col', { style: 'gap:4px' }, visitBox(n.visit)) : null, field('조치', act), field('이유', why, '후기를 숨기면 쓴 사람에게 보입니다.'), b));
  };
  const back = (x) => { const b = h('button.btn', { type: 'button' }, '다시 보이게 하기'); b.onclick = busy(b, err, async () => { await api('admin/doctors/' + x.id + '/show', {}); toast('저장했습니다.'); route(); }); return li(h('div.between', null, x.name, b)); };
  show('운영: 의사', false, admTabs('#/admin/doctors'), h('p.sub', null, '건강과 관련될 수 있어 후기를 쓴 사람과 알려 온 사람은 보여 주지 않습니다.'), err, d.notes.length ? h('ul.cards', null, d.notes.map(row)) : h('p.sub', null, '처리할 내용이 없습니다.'), d.hidden.length ? h('section', null, h('h2', null, '숨긴 의사'), h('ul.cards', null, d.hidden.map(back))) : null);
}
const admTabs = (on) => h('div.chips', null, [['#/admin', '처리할 신고'], ['#/admin/done', '처리한 신고'], ['#/admin/doctors', '의사'], ['#/admin/users', '회원'], ['#/admin/log', '기록']].map(([to, n]) => h('a.btn', { href: to, 'aria-current': to === on ? 'page' : null }, n)));
const li = (...k) => h('li', { style: 'padding:12px 0;border-bottom:1px solid var(--line)' }, ...k);
async function aList(g, done) {
  const d = await api('admin/reports' + (done ? '?done=1' : ''));
  if (g !== gen) return;
  show('운영: 신고', false, admTabs(done ? '#/admin/done' : '#/admin'), d.reports.length ? h('ul.cards', null, d.reports.map((r) => li(h('div.between', null, h('a', { href: '#/admin/report/' + r.id, style: 'font-weight:600;padding:8px 0' }, r.reason), r.appeal ? h('span.tag', null, '이의') : null), h('p', null, r.name + (r.title ? ', ' + r.title : r.review ? ', 후기' : '')), h('p.sub', null, ago(r.at) + (r.result ? ', ' + r.result : ''))))) : h('p.sub', null, done ? '처리한 신고가 없습니다.' : '처리할 신고가 없습니다.'));
}
const facts = (p) => h('div.line', null, h('a', { href: '#/admin/user/' + p.id, style: 'font-weight:600;padding:8px 0;display:inline-block' }, p.name), p.ban ? h('p.err', null, '정지 중 (' + until(p.ban) + '): ' + p.ban.reason) : null, h('p.sub', null, '신고받은 횟수 ' + p.reported + ', 지난 조치 ' + p.hits));
const DAYS = [[0, '정지하지 않음'], [7, '7일 정지'], [30, '30일 정지'], [-1, '기한 없이 정지']];
async function aReport(g, id) {
  const d = await api('admin/reports/' + id);
  if (g !== gen) return;
  const err = errBox(), b = h('button.btn.main', { type: 'submit' }, '처리하기'), why = h('textarea', { rows: 3, maxLength: 500 }), talk = h('div');
  const see = h('button.btn', { type: 'button' }, '두 사람의 대화 보기 (기록이 남습니다)');
  see.onclick = busy(see, err, async () => { const c = await api('admin/reports/' + id + '/chat', {}); talk.replaceChildren(h('div.line.col', null, c.messages.map((m) => h('div', null, h('p.sub', null, m.name + (m.about ? ' (신고된 회원)' : ' (신고한 회원)') + ', ' + m.title), h('p.pre', null, m.text))))); see.hidden = true; });
  let form = null;
  if (!d.done) {
    const hide = (d.item && !d.item.removed && !d.item.hidden) || (d.review && !d.review.hidden) ? check(d.review ? '이 후기 숨기기' : '이 글 숨기기', false) : null, days = select(DAYS, 0), same = d.same ? check('같은 대상에 대한 다른 신고 ' + d.same + '건도 함께 처리', true) : null;
    const undo = check(d.review ? '후기를 다시 보이게 합니다' : d.item ? '글을 다시 보이게 합니다' : '정지를 풉니다', false);
    form = h('form.line.col', null, h('h2', { style: 'margin:0' }, '조치'), d.appeal ? undo : [hide, d.about.gone || d.about.admin ? null : field('회원 정지', days), same],
      field(d.appeal ? '회원에게 보낼 답변' : '회원에게 보일 이유', why, d.appeal ? '' : '글을 숨기거나 회원을 정지할 때 씁니다. 누가 신고했는지 드러나지 않게 써 주세요.'), b);
    const name = () => {
      const acts = d.appeal ? [undo.input.checked ? '조치 풀기' : '조치 유지하기'] : [hide && hide.input.checked && (d.review ? '후기 숨기기' : '글 숨기기'), +days.value && DAYS.find((x) => x[0] === +days.value)[1] + '하기'].filter(Boolean);
      b.textContent = acts.length ? acts.join(', ') : '조치 없이 신고 닫기';
    };
    form.addEventListener('change', name); name();
    form.onsubmit = busy(b, err, async () => {
      await api('admin/reports/' + id + '/resolve', d.appeal ? { undo: undo.input.checked, reason: why.value } : { hide: !!(hide && hide.input.checked), days: +days.value, same: !!(same && same.input.checked), reason: why.value });
      await refresh(); toast('처리했습니다.'); go('#/admin');
    });
  }
  show(d.reason, false, admTabs(''), h('p.sub', null, '#' + id + ', ' + ago(d.at) + ', 보낸 회원: ' + d.from.name), d.text ? h('p.pre', null, d.text) : h('p.sub', null, '자세한 내용을 쓰지 않았습니다.'),
    h('section', null, h('h2', null, d.appeal ? '이의를 낸 회원' : '신고된 회원'), facts(d.about)),
    d.snap ? h('section.line', null, h('h2', null, d.snap.score ? '신고할 때의 후기' : '신고할 때의 글'), h('strong', null, d.snap.title + ', ' + (d.snap.score ? SCORE[d.snap.score] : money(d.snap.price))), h('p.pre', null, d.snap.descr), d.snap.score ? null : !d.item || d.item.removed ? h('p.sub', null, '지금은 지워진 글입니다.') : h('a', { href: '#/item/' + d.item.id, style: 'display:inline-block;padding:10px 0' }, d.item.hidden ? '지금 글 보기 (숨김)' : '지금 글 보기')) : null,
    d.talked ? [see, talk] : null, d.done ? h('p.box', null, '처리 결과: ' + d.result + (d.answer ? '. 답변: ' + d.answer : '')) : form, err);
}
async function aUsers(g) {
  const q = h('input', { type: 'search', 'aria-label': '이름이나 이메일', placeholder: '이름이나 이메일' }), list = h('ul.cards');
  let t = 0, n = 0;
  const load = async () => { const k = ++n, d = await api('admin/users?q=' + encodeURIComponent(q.value)); if (k === n) list.replaceChildren(...(d.users.length ? d.users.map((u) => li(facts(u), h('p.sub', null, u.email))) : [li('찾는 회원이 없습니다.')])); };
  q.oninput = () => { clearTimeout(t); t = setTimeout(() => load().catch((e) => toast(e.message)), 250); };
  await load();
  if (g === gen) show('운영: 회원', false, admTabs('#/admin/users'), q, list);
}
async function aUser(g, id) {
  const d = await api('admin/users/' + id);
  if (g !== gen) return;
  const err = errBox(), why = h('textarea', { rows: 2, maxLength: 500 }), days = select(d.ban ? [[0, '정지 풀기'], ...DAYS.slice(1)] : DAYS.slice(1), d.ban ? 0 : 7), b = h('button.btn.main', { type: 'submit' }, '저장하기');
  const form = h('form.line.col', null, h('h2', { style: 'margin:0' }, '이용 정지'), field('기간', days), field('회원에게 보일 이유', why), b);
  form.onsubmit = busy(b, err, async () => { await api('admin/users/' + id + '/ban', { days: +days.value, reason: why.value }); toast('저장했습니다.'); route(); });
  const item = (i) => {
    const w = h('input', { maxLength: 500, 'aria-label': i.title + ': 이유', placeholder: '이유' }), x = h('button.btn', { type: 'button' }, i.hidden != null ? '다시 보이게 하기' : '숨기기');
    x.onclick = busy(x, err, async () => { await api('admin/items/' + i.id + '/hide', { on: i.hidden == null, reason: w.value }); toast('저장했습니다.'); route(); });
    return card(i, h('div.col', { style: 'padding:10px 0 16px' }, i.hidden != null ? h('p.err', null, '숨김: ' + i.hidden) : null, h('div.row', { style: 'flex-wrap:nowrap' }, h('div.grow', null, w), x)));
  };
  show(d.name, false, admTabs(''), h('dl', null, [['이메일', d.email || '없음'], ['동네', d.area], ['가입', new Date(d.since * 1000).toLocaleDateString('ko-KR')], ['신고받은 횟수', d.reported], ['지난 조치', d.hits], ['상태', d.gone ? '탈퇴' : d.admin ? '운영자' : d.ban ? '정지 중 (' + until(d.ban) + '): ' + d.ban.reason : '이용 중']].map(([k, v]) => [h('dt', null, k), h('dd', null, String(v))])),
    err, d.gone || d.admin ? null : form, h('section', null, h('h2', null, '올린 물건 ' + d.items.length + '개'), h('ul.cards', null, d.items.map(item))));
}
async function aLog(g) {
  const d = await api('admin/log');
  if (g === gen) show('운영: 기록', false, admTabs('#/admin/log'), h('p.sub', null, '운영자가 한 일이 모두 남습니다. 이 화면에서는 지울 수 없습니다.'), h('ul.cards', null, d.log.map((l) => li(h('strong', null, l.what), h('p', null, l.name + (l.title ? ', ' + l.title : '') + (l.report ? ', 신고 #' + l.report : '')), l.reason ? h('p.pre', null, '이유: ' + l.reason) : null, h('p.sub', null, l.admin + ', ' + new Date(l.at * 1000).toLocaleString('ko-KR'))))));
}

const ROUTES = [[/^$/, vList], [/^item\/(\d+)$/, vItem], [/^bundle\/(\d+)$/, async (g, id) => { const u = await api('users/' + id); if (g === gen) vList(g, id, u.name); }], [/^user\/(\d+)$/, vUser], [/^login$/, vLogin], [/^join$/, vJoin],
  [/^post$/, vPost, 1], [/^edit\/(\d+)$/, vPost, 1], [/^chats$/, vChats, 1], [/^chat\/(\d+)$/, vChat, 1], [/^mine$/, vMine, 1], [/^account$/, vAccount, 1], [/^report\/(item|user|review)\/(\d+)$/, vReport, 1], [/^appeal$/, (g) => vAppeal(g), 1], [/^appeal\/(item|review)\/(\d+)$/, vAppeal, 1], [/^done\/(\d+)$/, vDone, 1], [/^review\/(\d+)$/, vReview, 1],
  [/^doctors$/, vDocs], [/^doctor\/new$/, vDocNew, 1], [/^doctor\/(\d+)$/, vDoc], [/^doctor\/(\d+)\/(visit|page)$/, vVisit, 1], [/^doctor\/(\d+)\/note$/, vDocNote, 1], [/^doctor\/(\d+)\/note\/(\d+)$/, vDocNote, 1], [/^admin\/doctors$/, aDocs, 2],
  [/^admin$/, (g) => aList(g), 2], [/^admin\/done$/, (g) => aList(g, true), 2], [/^admin\/report\/(\d+)$/, aReport, 2], [/^admin\/users$/, aUsers, 2], [/^admin\/user\/(\d+)$/, aUser, 2], [/^admin\/log$/, aLog, 2]];
async function route() {
  const g = ++gen, path = location.hash.replace(/^#\/?/, '');
  try {
    if (!C) await refresh(); else drawNav();
    for (const [rx, fn, auth] of ROUTES) {
      const m = rx.exec(path);
      if (!m) continue;
      if (auth && !C.me) { want = location.hash; location.replace('#/login'); return; }
      if (auth === 2 && !C.me.admin) break;
      return await fn(g, ...m.slice(1).map((x) => (/^\d+$/.test(x) ? +x : x)));
    }
    show(T('없는 화면입니다'), false, h('a.btn.main', { href: '#/' }, T('목록으로 가기')));
  } catch (e) { if (g === gen) show(T('열지 못했습니다'), false, h('p', { role: 'alert' }, e.message), h('a.btn.main', { href: '#/' }, T('목록으로 가기'))); }
}
// 물건을 보고 돌아왔을 때 보던 자리로 갑니다.
addEventListener('click', (e) => { if (e.target.closest && e.target.closest('a.card') && /^(#\/)?$/.test(location.hash)) listScroll = scrollY; });
const home = document.getElementById('home'), lang = document.getElementById('lang');
document.documentElement.lang = LANG; home.textContent = T('중고거래'); nav.setAttribute('aria-label', T('주 메뉴'));
lang.textContent = LANG === 'ja' ? '한국어' : '日本語'; lang.lang = LANG === 'ja' ? 'ko' : 'ja';
lang.onclick = () => { try { localStorage.setItem('lang', LANG === 'ja' ? 'ko' : 'ja'); } catch (e) { return toast(T('다시 시도해 주세요.')); } location.reload(); };
addEventListener('hashchange', route);
setInterval(() => { if (C && C.me && !document.hidden) refresh().catch(() => {}); }, 20000);
route();
