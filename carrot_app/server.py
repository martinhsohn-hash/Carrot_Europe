# coding: utf-8
"""중고거래 첫 버전 서버. 파이썬 기본 기능만 씁니다.

실행:        python server.py
예시 넣기:   python server.py --sample
신고 보기:   python server.py --reports
운영자 지정: python server.py --admin 이메일   (빼기: --unadmin 이메일)

시험 방식(DEV)에서는 메일을 보내지 않고 로그인 번호를 화면에 보여 줍니다.
그래서 이 컴퓨터(127.0.0.1)에서만 열립니다. 인터넷에 올리려면 send_code를
실제 메일 발송으로 바꾸고 DEV를 꺼야 합니다.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

DEV = True
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')
CATS = ['가구', '가전', '육아', '책', '옷', '주방', '기타']
AREAS = ['파리 %d구' % n for n in range(1, 21)] + ['불로뉴', '이시레물리노', '뇌이', '르발루아', '뱅센', '그 밖의 근교']
LANGS = ['한국어', '日本語', 'Français', 'English']
REASONS = ['돈을 먼저 보내라고 합니다', '물건이 설명과 다릅니다', '팔 수 없는 물건입니다', '불쾌한 말을 합니다', '다른 문제입니다']
# 다녀온 의사
SPECS = ['일반의', '소아과', '치과', '산부인과', '피부과', '안과', '이비인후과', '영상검사', '정형외과', '심장내과', '소화기내과', '신경과', '정신과', '심리상담', '비뇨기과', '치아 교정', '조산사', '물리치료', '도수치료', '그 밖의 과']
SLUGS = [('medecin-generaliste', 0), ('pediatre', 1), ('orthodontiste', 15), ('dentiste', 2), ('chirurgien-dentiste', 2), ('gynecologue', 3), ('dermatologue', 4), ('ophtalmologue', 5), ('orl', 6), ('radiologue', 7),
         ('chirurgien-orthopediste', 8), ('cardiologue', 9), ('gastro-enterologue', 10), ('neurologue', 11), ('psychiatre', 12), ('psychologue', 13), ('urologue', 14), ('sage-femme', 16), ('masseur-kinesitherapeute', 17), ('osteopathe', 18)]
SECTORS = ['섹터 1', '섹터 2, OPTAM 가입', '섹터 2', '비협약', '잘 모름']
TALKS = ['한국어', '일본어', '영어', '프랑스어']
TYPES = ['첫 진료', '재진', '검사나 시술']
WAITS = ['3일 안', '1주 안', '2주 안', '한 달 안', '한 달 넘게']
GOOD = ['설명을 자세히 해 줌', '질문을 잘 받아 줌', '제시간에 시작함', '진료비를 미리 알려 줌', '카드로 낼 수 있음', '보험 서류를 잘 써 줌', '아이와 가기 편함']
BAD = ['30분 넘게 기다림', '설명이 짧았음', '페이지와 금액이 달랐음', '현금이나 수표만 받음', '의사 쪽에서 예약을 바꿈']
AGAIN = ['네', '잘 모르겠어요', '아니요']
NEWP = ['받음', '받지 않음', '적혀 있지 않음']
DOC_REASONS = ['예약 페이지가 열리지 않습니다', '이름, 과, 동네가 틀립니다', '병명이나 개인정보가 적혀 있습니다', '사실과 다른 후기입니다', '의사 본인이 수정이나 삭제를 원합니다', '다른 문제입니다']
STATIC = {'/': ('index.html', 'text/html; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
          '/ja.js': ('ja.js', 'text/javascript; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8')}
SESSION_DAYS = 30
MAX_JSON, MAX_PHOTO, MAX_PHOTOS, PAGE = 64 * 1024, 3 * 1024 * 1024, 10, 24
WRITE = threading.Lock()
REVIEW_TIME = 14 * 86400  # 후기를 쓸 수 있는 기간
FOREVER = 4102444800  # 기한 없는 정지

SCHEMA = '''
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT NOT NULL, area TEXT NOT NULL, langs TEXT NOT NULL,
  agreed INTEGER NOT NULL, created INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS codes(email TEXT PRIMARY KEY, hash TEXT NOT NULL, expires INTEGER NOT NULL, tries INTEGER NOT NULL DEFAULT 0, join_hash TEXT);
CREATE TABLE IF NOT EXISTS hits(k TEXT NOT NULL, at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS hits_k ON hits(k, at);
CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, uid INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, uid INTEGER NOT NULL, title TEXT NOT NULL, price INTEGER NOT NULL, cat TEXT NOT NULL, area TEXT NOT NULL,
  descr TEXT NOT NULL, bundle INTEGER NOT NULL, status INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL, done_at INTEGER, removed INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS items_uid ON items(uid);
CREATE TABLE IF NOT EXISTS photos(id TEXT PRIMARY KEY, uid INTEGER NOT NULL, item INTEGER, pos INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS photos_item ON photos(item, pos);
CREATE TABLE IF NOT EXISTS likes(uid INTEGER NOT NULL, item INTEGER NOT NULL, PRIMARY KEY(uid, item));
CREATE TABLE IF NOT EXISTS threads(id INTEGER PRIMARY KEY, item INTEGER NOT NULL, buyer INTEGER NOT NULL, seller INTEGER NOT NULL,
  meet_at TEXT, meet_place TEXT, meet_by INTEGER, meet_ok INTEGER NOT NULL DEFAULT 0, read_b INTEGER NOT NULL DEFAULT 0, read_s INTEGER NOT NULL DEFAULT 0, UNIQUE(item, buyer));
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, thread INTEGER NOT NULL, uid INTEGER NOT NULL, text TEXT NOT NULL, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS messages_thread ON messages(thread, id);
CREATE TABLE IF NOT EXISTS blocks(uid INTEGER NOT NULL, other INTEGER NOT NULL, PRIMARY KEY(uid, other));
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, uid INTEGER NOT NULL, other INTEGER NOT NULL, item INTEGER, reason TEXT NOT NULL, text TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, admin INTEGER NOT NULL, what TEXT NOT NULL, other INTEGER, item INTEGER, report INTEGER, reason TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, item INTEGER NOT NULL, author INTEGER NOT NULL, target INTEGER NOT NULL, score INTEGER NOT NULL, text TEXT NOT NULL,
  created INTEGER NOT NULL, hidden INTEGER NOT NULL DEFAULT 0, hide_reason TEXT NOT NULL DEFAULT '', UNIQUE(item, author));
CREATE INDEX IF NOT EXISTS reviews_target ON reviews(target);
CREATE TABLE IF NOT EXISTS barred(hash TEXT PRIMARY KEY, until INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS doctors(id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, name TEXT NOT NULL, spec TEXT NOT NULL, area TEXT NOT NULL, sector TEXT NOT NULL, created INTEGER NOT NULL,
  hidden INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, doctor INTEGER NOT NULL, uid INTEGER NOT NULL, kind TEXT NOT NULL, fee INTEGER, data TEXT NOT NULL, text TEXT NOT NULL, agreed INTEGER NOT NULL,
  hidden INTEGER NOT NULL DEFAULT 0, hide_reason TEXT NOT NULL DEFAULT '', UNIQUE(doctor, uid, kind));
CREATE INDEX IF NOT EXISTS visits_uid ON visits(uid);
CREATE TABLE IF NOT EXISTS docnotes(id INTEGER PRIMARY KEY, doctor INTEGER NOT NULL, visit INTEGER, uid INTEGER NOT NULL, reason TEXT NOT NULL, text TEXT NOT NULL, created INTEGER NOT NULL, done INTEGER NOT NULL DEFAULT 0);
'''
# 먼저 만든 자료에도 새 칸을 더합니다.
ADD = [('users', 'admin', 'INTEGER NOT NULL DEFAULT 0'), ('users', 'banned', 'INTEGER NOT NULL DEFAULT 0'), ('users', 'ban_reason', "TEXT NOT NULL DEFAULT ''"),
       ('items', 'hidden', 'INTEGER NOT NULL DEFAULT 0'), ('items', 'hide_reason', "TEXT NOT NULL DEFAULT ''"),
       ('items', 'buyer', 'INTEGER'), ('messages', 'sys', 'INTEGER NOT NULL DEFAULT 0'), ('reports', 'review', 'INTEGER'),
       ('reports', 'snap', "TEXT NOT NULL DEFAULT ''"), ('reports', 'done', 'INTEGER NOT NULL DEFAULT 0'), ('reports', 'result', "TEXT NOT NULL DEFAULT ''"), ('reports', 'answer', "TEXT NOT NULL DEFAULT ''")]


class Err(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def now():
    return int(time.time())


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def connect():
    c = sqlite3.connect(os.path.join(DATA, 'market.db'), timeout=10)
    c.row_factory = sqlite3.Row
    return c


def setup():
    os.makedirs(os.path.join(DATA, 'photos'), exist_ok=True)
    c = connect()
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript(SCHEMA)
    for t, k, kind in ADD:
        if k not in [r['name'] for r in c.execute('PRAGMA table_info(%s)' % t)]:
            c.execute('ALTER TABLE %s ADD COLUMN %s %s' % (t, k, kind))
    c.commit()
    c.close()


def one(c, sql, *a):
    return c.execute(sql, a).fetchone()


def rows(c, sql, *a):
    return c.execute(sql, a).fetchall()


# ---- 입력 확인 ----
def josa(w, a, b):
    """받침에 맞는 조사를 붙입니다: 제목을, 종류를"""
    return w + (a if (ord(w[-1]) - 0xAC00) % 28 else b)


def text(b, key, label, top, low=1, lines=False):
    v = b.get(key, '')
    if not isinstance(v, str):
        raise Err(400, josa(label, '을', '를') + ' 다시 확인해 주세요.')
    v = ''.join(ch for ch in v.replace('\r\n', '\n') if ch >= ' ' and ch != '\x7f' or (lines and ch == '\n')).strip()
    if len(v) < low:
        raise Err(400, josa(label, '을', '를') + (' %d자 이상' % low if low > 1 else '') + ' 넣어 주세요.')
    if len(v) > top:
        raise Err(400, '%s %d자까지 쓸 수 있습니다.' % (josa(label, '은', '는'), top))
    return v


def pick(b, key, options, label):
    if b.get(key) not in options:
        raise Err(400, josa(label, '을', '를') + ' 골라 주세요.')
    return b[key]


def cents(v):
    m = re.match(r'^(\d{1,6})(?:[.,](\d{1,2}))?$', str(v).strip(), re.ASCII)
    if not m:
        raise Err(400, '가격은 45 또는 45,50처럼 숫자로 넣어 주세요.')
    n = int(m.group(1)) * 100 + int((m.group(2) or '0').ljust(2, '0'))
    if n > 10000000:
        raise Err(400, '가격은 100,000 €까지 넣을 수 있습니다.')
    return n


def email_of(b):
    e = str(b.get('email', '')).strip().lower()
    if len(e) > 254 or not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', e):
        raise Err(400, '이메일 주소를 다시 확인해 주세요.')
    return e


def limit(c, key, most, secs):
    """정해진 시간 안의 횟수를 제한합니다."""
    t = now()
    c.execute('DELETE FROM hits WHERE at<?', (t - 86400,))
    if one(c, 'SELECT count(*) n FROM hits WHERE k=? AND at>?', key, t - secs)['n'] >= most:
        raise Err(429, '너무 많이 시도했습니다. 잠시 뒤에 다시 해 주세요.')
    c.execute('INSERT INTO hits VALUES(?,?)', (key, t))


def clean_jpeg(d):
    """사진에서 촬영 위치 같은 숨은 정보를 지웁니다."""
    if d[:2] != b'\xff\xd8':
        raise Err(400, '사진 파일이 아닙니다.')
    out, i = [b'\xff\xd8'], 2
    while i + 4 <= len(d):
        if d[i] != 0xFF:
            break
        m = d[i + 1]
        if m == 0xFF:
            i += 1
            continue
        n = int.from_bytes(d[i + 2:i + 4], 'big')
        if n < 2 or i + 2 + n > len(d):
            break
        if m == 0xDA:
            end = d.rfind(b'\xff\xd9')
            if end < i:
                break
            out.append(d[i:end + 2])
            return b''.join(out)
        if not (0xE1 <= m <= 0xEF or m == 0xFE):
            out.append(d[i:i + 2 + n])
        i += 2 + n
    raise Err(400, '사진 파일이 손상되었습니다.')


def photo_path(pid):
    return os.path.join(DATA, 'photos', pid + '.jpg')


def drop_photos(c, ids):
    for p in ids:
        c.execute('DELETE FROM photos WHERE id=?', (p,))
        try:
            os.remove(photo_path(p))
        except FileNotFoundError:
            pass


# ---- 로그인 ----
def send_code(email, code):
    if not DEV:
        raise Err(503, '메일 발송이 아직 연결되지 않았습니다.')


def api_code(h, c, me, b):
    e = email_of(b)
    limit(c, 'ip:' + h.client_address[0], 60, 600)
    limit(c, 'mail:' + e, 5, 600)
    code = '%06d' % secrets.randbelow(1000000)
    send_code(e, code)
    c.execute('INSERT OR REPLACE INTO codes(email,hash,expires,tries,join_hash) VALUES(?,?,?,0,NULL)', (e, sha(e + code), now() + 600))
    return {'dev_code': code} if DEV else {}


def start(h, c, uid):
    t = secrets.token_urlsafe(32)
    c.execute('DELETE FROM sessions WHERE expires<?', (now(),))
    c.execute('INSERT INTO sessions VALUES(?,?,?)', (sha(t), uid, now() + SESSION_DAYS * 86400))
    h.cookie = 'sid=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d%s' % (t, SESSION_DAYS * 86400, '' if DEV else '; Secure')


def api_login(h, c, me, b):
    e = email_of(b)
    r = one(c, 'SELECT * FROM codes WHERE email=?', e)
    if not r or r['expires'] < now() or r['tries'] >= 5 or r['join_hash']:
        raise Err(400, '번호가 만료되었습니다. 새 번호를 받아 주세요.')
    c.execute('UPDATE codes SET tries=tries+1 WHERE email=?', (e,))
    if not hmac.compare_digest(r['hash'], sha(e + str(b.get('code', '')).strip())):
        c.commit()
        raise Err(400, '번호가 맞지 않습니다. 다시 확인해 주세요.')
    u = one(c, 'SELECT id FROM users WHERE email=?', e)
    if u:
        c.execute('DELETE FROM codes WHERE email=?', (e,))
        start(h, c, u['id'])
        return {'new': False}
    t = secrets.token_urlsafe(24)
    c.execute('UPDATE codes SET join_hash=?, expires=? WHERE email=?', (sha(t), now() + 1800, e))
    return {'new': True, 'token': t}


def langs_of(b):
    v = b.get('langs')
    if not isinstance(v, list) or not v or any(x not in LANGS for x in v):
        raise Err(400, '읽을 수 있는 언어를 하나 이상 골라 주세요.')
    return ','.join(x for x in LANGS if x in v)


def api_join(h, c, me, b):
    e = email_of(b)
    r = one(c, 'SELECT * FROM codes WHERE email=?', e)
    if not r or not r['join_hash'] or r['expires'] < now() or not hmac.compare_digest(r['join_hash'], sha(str(b.get('token', '')))):
        raise Err(400, '가입 시간이 지났습니다. 이메일부터 다시 시작해 주세요.')
    name, area, langs = text(b, 'name', '보일 이름', 20, 2), pick(b, 'area', AREAS, '동네'), langs_of(b)
    if not all(b.get(k) is True for k in ('adult', 'terms', 'privacy')):
        raise Err(400, '필수 항목을 모두 확인해 주세요.')
    bar = one(c, 'SELECT until FROM barred WHERE hash=?', sha(e))
    if bar and bar['until'] > now():
        raise Err(403, '이용이 정지된 이메일이라 지금은 가입할 수 없습니다.')
    uid = c.execute('INSERT INTO users(email,name,area,langs,agreed,created) VALUES(?,?,?,?,?,?)', (e, name, area, langs, now(), now())).lastrowid
    c.execute('DELETE FROM codes WHERE email=?', (e,))
    start(h, c, uid)
    return {}


def api_logout(h, c, me, b):
    c.execute('DELETE FROM sessions WHERE hash=?', (sha(h.sid()),))
    h.cookie = 'sid=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'
    return {}


def api_me(h, c, me, q):
    d = {'dev': DEV, 'cats': CATS, 'areas': AREAS, 'langs': LANGS, 'reasons': REASONS, 'me': None,
         'doc': {'specs': SPECS, 'sectors': SECTORS, 'talks': TALKS, 'types': TYPES, 'waits': WAITS, 'good': GOOD, 'bad': BAD, 'again': AGAIN, 'newp': NEWP, 'reasons': DOC_REASONS, 'halves': halves()}}
    if me:
        d['me'] = {'id': me['id'], 'name': me['name'], 'area': me['area'], 'langs': me['langs'].split(','), 'email': me['email'], 'admin': bool(me['admin']),
                   'ban': {'until': me['banned'], 'forever': me['banned'] >= FOREVER, 'reason': me['ban_reason']} if me['banned'] > now() else None}
        if me['admin']:
            d['todo'] = one(c, 'SELECT (SELECT count(*) FROM reports WHERE done=0) + (SELECT count(*) FROM docnotes WHERE done=0) n')['n']
        d['unread'] = one(c, '''SELECT count(*) n FROM messages m JOIN threads t ON t.id=m.thread WHERE m.uid<>? AND
            ((t.buyer=? AND m.id>t.read_b) OR (t.seller=? AND m.id>t.read_s))''', me['id'], me['id'], me['id'])['n']
    return d


# ---- 물건 ----
NOBLOCK = ' AND NOT EXISTS(SELECT 1 FROM blocks b WHERE (b.uid=:me AND b.other=i.uid) OR (b.uid=i.uid AND b.other=:me))'
SEEN = NOBLOCK + ' AND i.hidden=0 AND NOT EXISTS(SELECT 1 FROM users v WHERE v.id=i.uid AND v.banned>:now)'
FIRST = '(SELECT id FROM photos p WHERE p.item=i.id ORDER BY pos LIMIT 1) photo'


def card(r):
    return {k: r[k] for k in ('id', 'title', 'price', 'cat', 'area', 'status', 'bundle', 'created', 'photo')}


def api_items(h, c, me, q):
    w, a = 'i.removed=0', {'me': me['id'] if me else 0, 'now': now()}
    if q.get('q', '').strip():
        for n, word in enumerate(q['q'].split()[:5]):
            w += " AND (i.title LIKE :w%d ESCAPE '!' OR i.descr LIKE :w%d ESCAPE '!')" % (n, n)
            a['w%d' % n] = '%' + re.sub(r'([!%_])', r'!\1', word[:50]) + '%'
    for k in ('cat', 'area'):
        if q.get(k):
            w += ' AND i.%s=:%s' % (k, k)
            a[k] = q[k]
    if q.get('max'):
        w += ' AND i.price<=:max'
        a['max'] = cents(q['max'])
    if q.get('free'):
        w += ' AND i.price=0'
    w += ' AND i.status=0' if q.get('open') else ' AND i.status<2'
    if q.get('seller'):
        w += ' AND i.uid=:seller'
        a['seller'] = num(q['seller'])
    if q.get('bundle'):
        w += ' AND i.bundle=1'
    if q.get('before'):
        w += ' AND i.id<:before'
        a['before'] = num(q['before'])
    r = c.execute('SELECT i.*, %s FROM items i WHERE %s%s ORDER BY i.id DESC LIMIT %d' % (FIRST, w, SEEN, PAGE + 1), a).fetchall()
    return {'items': [card(x) for x in r[:PAGE]], 'more': len(r) > PAGE}


def num(v):
    if not re.match(r'^\d{1,15}$', str(v), re.ASCII):
        raise Err(400, '주소가 올바르지 않습니다.')
    return int(v)


def get_item(c, me, iid):
    a = {'id': iid, 'me': me['id'] if me else 0, 'now': now()}
    who = '' if me and me['admin'] else ' AND (i.uid=:me OR (1=1%s))' % SEEN
    r = c.execute('SELECT i.*, %s FROM items i WHERE i.id=:id AND i.removed=0%s' % (FIRST, who), a).fetchone()
    if not r:
        raise Err(404, '지워졌거나 볼 수 없는 물건입니다.')
    return r


def own_item(c, me, iid):
    r = get_item(c, me, iid)
    if r['uid'] != me['id']:
        raise Err(403, '내가 올린 물건만 바꿀 수 있습니다.')
    return r


# 후기는 두 사람이 모두 썼거나 쓸 수 있는 기간이 끝난 뒤에 보입니다. 상대 후기를 보고 맞받아 쓰지 못하게 하기 위해서입니다.
REVIEWS = 'FROM reviews r JOIN items i ON i.id=r.item WHERE r.target=? AND (r.author=? OR (r.hidden=0 AND (i.done_at<? OR (SELECT count(*) FROM reviews z WHERE z.item=r.item)=2)))'


def person(c, uid):
    u = one(c, 'SELECT * FROM users WHERE id=?', uid)
    v = one(c, 'SELECT count(*) n, coalesce(sum(r.score=3),0) good ' + REVIEWS, uid, 0, now() - REVIEW_TIME)
    return {'reviews': v['n'], 'good': v['good'], 'id': u['id'], 'name': u['name'], 'area': '' if u['deleted'] else u['area'], 'langs': [] if u['deleted'] else u['langs'].split(','),
            'since': u['created'], 'gone': bool(u['deleted']), 'sold': one(c, 'SELECT count(*) n FROM items WHERE uid=? AND status=2 AND removed=0', uid)['n']}


def api_item(h, c, me, q, iid):
    r = get_item(c, me, iid)
    d = card(r)
    if r['hidden']:
        d['hidden'] = r['hide_reason']  # 올린 사람과 운영자만 여기까지 옵니다.
    d.update(descr=r['descr'], mine=bool(me and me['id'] == r['uid']), seller=person(c, r['uid']),
             photos=[p['id'] for p in rows(c, 'SELECT id FROM photos WHERE item=? ORDER BY pos', iid)],
             liked=bool(me and one(c, 'SELECT 1 FROM likes WHERE uid=? AND item=?', me['id'], iid)),
             others=one(c, 'SELECT count(*) n FROM items WHERE uid=? AND bundle=1 AND removed=0 AND status<2 AND id<>?', r['uid'], iid)['n'] if r['bundle'] else 0)
    return d


def item_fields(b):
    return (text(b, 'title', '제목', 60, 2), 0 if b.get('free') is True else cents(b.get('price', '')), pick(b, 'cat', CATS, '종류'),
            pick(b, 'area', AREAS, '동네'), text(b, 'descr', '설명', 2000, 0, True), 1 if b.get('bundle') is True else 0)


def set_photos(c, me, iid, ids):
    if not isinstance(ids, list) or len(ids) > MAX_PHOTOS or len(set(map(str, ids))) != len(ids):
        raise Err(400, '사진은 %d장까지 올릴 수 있습니다.' % MAX_PHOTOS)
    for p in ids:
        if not one(c, 'SELECT 1 FROM photos WHERE id=? AND uid=? AND (item IS NULL OR item=?)', str(p), me['id'], iid):
            raise Err(400, '사진을 다시 올려 주세요.')
    old = [r['id'] for r in rows(c, 'SELECT id FROM photos WHERE item=?', iid)]
    for n, p in enumerate(ids):
        c.execute('UPDATE photos SET item=?, pos=? WHERE id=?', (iid, n, p))
    return [p for p in old if p not in ids]


def api_post(h, c, me, b):
    f = item_fields(b)
    if f[1] == 0 and b.get('free') is not True:
        raise Err(400, '가격이 0이면 무료 나눔을 골라 주세요.')
    limit(c, 'post:%d' % me['id'], 50, 86400)
    iid = c.execute('INSERT INTO items(uid,title,price,cat,area,descr,bundle,created) VALUES(?,?,?,?,?,?,?,?)', (me['id'],) + f + (now(),)).lastrowid
    set_photos(c, me, iid, b.get('photos', []))
    return {'id': iid}


def api_edit(h, c, me, b, iid):
    own_item(c, me, iid)
    f = item_fields(b)
    if f[1] == 0 and b.get('free') is not True:
        raise Err(400, '가격이 0이면 무료 나눔을 골라 주세요.')
    c.execute('UPDATE items SET title=?,price=?,cat=?,area=?,descr=?,bundle=? WHERE id=?', f + (iid,))
    drop_photos(c, set_photos(c, me, iid, b.get('photos', [])))
    return {'id': iid}


def api_status(h, c, me, b, iid):
    r = own_item(c, me, iid)
    s = b.get('status')
    if s not in (0, 1, 2) or isinstance(s, bool):
        raise Err(400, '상태를 다시 골라 주세요.')
    if s == r['status']:
        return {}
    if one(c, 'SELECT 1 FROM reviews WHERE item=?', iid):
        raise Err(400, '후기가 있는 거래는 되돌릴 수 없습니다.')
    buyer = None
    if s == 2 and b.get('buyer') is not None:
        buyer = num(b['buyer'])
        t = [x for x in partners(c, iid) if x['id'] == buyer]
        if not t:
            raise Err(400, '이 물건으로 대화한 회원만 고를 수 있습니다.')
        say(c, me, t[0]['thread'], '거래를 완료했습니다. 후기를 남겨 주세요.', 1)
    c.execute('UPDATE items SET status=?, done_at=?, buyer=? WHERE id=?', (s, now() if s == 2 else None, buyer, iid))
    return {}


def partners(c, iid):
    return [dict(x) for x in rows(c, """SELECT u.id, u.name, t.id thread FROM threads t JOIN users u ON u.id=t.buyer WHERE t.item=? AND u.deleted=0
        AND EXISTS(SELECT 1 FROM messages m WHERE m.thread=t.id AND m.uid=t.buyer) ORDER BY t.id DESC""", iid)]


def api_partners(h, c, me, q, iid):
    return {'title': own_item(c, me, iid)['title'], 'users': partners(c, iid)}


def deal(c, me, iid):
    """내가 후기를 쓸 수 있는 거래. 아니면 None."""
    r = one(c, 'SELECT * FROM items WHERE id=? AND status=2 AND buyer IS NOT NULL AND (uid=? OR buyer=?) AND done_at>?', iid, me['id'], me['id'], now() - REVIEW_TIME)
    return None if not r or one(c, 'SELECT 1 FROM reviews WHERE item=? AND author=?', iid, me['id']) else r


def api_deal(h, c, me, q, iid):
    r = deal(c, me, iid)
    if not r:
        raise Err(404, '후기를 쓸 수 있는 거래가 아니거나 이미 썼습니다.')
    return {'title': r['title'], 'name': name_of(c, r['buyer'] if r['uid'] == me['id'] else r['uid'])}


def api_review(h, c, me, b, iid):
    r = deal(c, me, iid)
    if not r:
        raise Err(400, '후기를 쓸 수 있는 거래가 아니거나 이미 썼습니다.')
    s = b.get('score')
    if s not in (1, 2, 3) or isinstance(s, bool):
        raise Err(400, '거래가 어땠는지 골라 주세요.')
    c.execute('INSERT INTO reviews(item,author,target,score,text,created) VALUES(?,?,?,?,?,?)',
              (iid, me['id'], r['buyer'] if r['uid'] == me['id'] else r['uid'], s, text(b, 'text', '후기', 500, 0, True), now()))
    return {}


def remove_item(c, iid):
    c.execute("UPDATE items SET removed=1, descr='' WHERE id=?", (iid,))
    c.execute('DELETE FROM likes WHERE item=?', (iid,))
    drop_photos(c, [r['id'] for r in rows(c, 'SELECT id FROM photos WHERE item=?', iid)])


def api_delete(h, c, me, b, iid):
    own_item(c, me, iid)
    remove_item(c, iid)
    return {}


def api_like(h, c, me, b, iid):
    get_item(c, me, iid)
    if b.get('on') is True:
        c.execute('INSERT OR IGNORE INTO likes VALUES(?,?)', (me['id'], iid))
    else:
        c.execute('DELETE FROM likes WHERE uid=? AND item=?', (me['id'], iid))
    return {}


def api_photo(h, c, me, raw):
    t = now()
    drop_photos(c, [r['id'] for r in rows(c, 'SELECT id FROM photos WHERE uid=? AND item IS NULL AND created<?', me['id'], t - 86400)])
    if one(c, 'SELECT count(*) n FROM photos WHERE uid=? AND item IS NULL', me['id'])['n'] >= 40:
        raise Err(429, '글에 넣지 않은 사진이 너무 많습니다. 내일 다시 올려 주세요.')
    d, pid = clean_jpeg(raw), secrets.token_hex(16)
    with open(photo_path(pid), 'wb') as f:
        f.write(d)
    c.execute('INSERT INTO photos(id,uid,created) VALUES(?,?,?)', (pid, me['id'], t))
    return {'id': pid}


def api_mine(h, c, me, q):
    y = int(time.mktime((time.localtime().tm_year, 1, 1, 0, 0, 0, 0, 0, -1)))
    s = one(c, 'SELECT count(*) n, coalesce(sum(price),0) p FROM items WHERE uid=? AND status=2 AND done_at>=?', me['id'], y)
    mine = rows(c, 'SELECT i.*, %s, (SELECT count(*) FROM threads t WHERE t.item=i.id) chats FROM items i WHERE i.uid=? AND i.removed=0 ORDER BY i.id DESC' % FIRST, me['id'])
    liked = c.execute('SELECT i.*, %s FROM items i JOIN likes l ON l.item=i.id AND l.uid=:me WHERE i.removed=0%s ORDER BY i.id DESC' % (FIRST, SEEN), {'me': me['id'], 'now': now()}).fetchall()
    todo = rows(c, '''SELECT id, title, uid, buyer, done_at FROM items i WHERE status=2 AND buyer IS NOT NULL AND (uid=? OR buyer=?) AND done_at>?
        AND NOT EXISTS(SELECT 1 FROM reviews r WHERE r.item=i.id AND r.author=?) ORDER BY done_at''', me['id'], me['id'], now() - REVIEW_TIME, me['id'])
    return {'review': [{'id': r['id'], 'title': r['title'], 'name': name_of(c, r['buyer'] if r['uid'] == me['id'] else r['uid']), 'until': r['done_at'] + REVIEW_TIME} for r in todo],
            'items': [dict(card(r), chats=r['chats'], hidden=r['hide_reason'] if r['hidden'] else None) for r in mine], 'liked': [card(r) for r in liked], 'sold': s['n'], 'sum': s['p']}


# ---- 회원 ----
def api_user(h, c, me, q, uid):
    u = one(c, 'SELECT deleted FROM users WHERE id=?', uid)
    if not u or u['deleted']:
        raise Err(404, '탈퇴했거나 없는 회원입니다.')
    m = me['id'] if me else 0
    v = rows(c, 'SELECT r.*, i.title, i.uid seller ' + REVIEWS + ' ORDER BY r.id DESC LIMIT 50', uid, m, now() - REVIEW_TIME)
    return dict(person(c, uid), list=[dict({k: r[k] for k in ('id', 'score', 'text', 'created', 'title')}, name=name_of(c, r['author']), mine=r['author'] == m, sold=r['seller'] == uid,
                                           hidden=r['hide_reason'] if r['hidden'] else None) for r in v], blocked=bool(me and one(c, 'SELECT 1 FROM blocks WHERE uid=? AND other=?', me['id'], uid)), mine=bool(me and me['id'] == uid))


def api_profile(h, c, me, b):
    c.execute('UPDATE users SET name=?,area=?,langs=? WHERE id=?', (text(b, 'name', '보일 이름', 20, 2), pick(b, 'area', AREAS, '동네'), langs_of(b), me['id']))
    return {}


def api_blocks(h, c, me, q):
    return {'users': [dict(r) for r in rows(c, 'SELECT u.id, u.name FROM blocks b JOIN users u ON u.id=b.other WHERE b.uid=?', me['id'])]}


def api_block(h, c, me, b, uid):
    if uid == me['id'] or not one(c, 'SELECT 1 FROM users WHERE id=?', uid):
        raise Err(400, '차단할 수 없는 회원입니다.')
    if b.get('on') is True:
        c.execute('INSERT OR IGNORE INTO blocks VALUES(?,?)', (me['id'], uid))
    else:
        c.execute('DELETE FROM blocks WHERE uid=? AND other=?', (me['id'], uid))
    return {}


def snap(c, iid, rev=None):
    """신고된 뒤 글을 고치거나 지워도 확인할 수 있게 그때의 글을 남깁니다."""
    r = one(c, 'SELECT title,price,descr FROM items WHERE id=?', iid) if iid else one(c, 'SELECT i.title, r.score, r.text descr FROM reviews r JOIN items i ON i.id=r.item WHERE r.id=?', rev) if rev else None
    return json.dumps(dict(r), ensure_ascii=False) if r else ''


def api_report(h, c, me, b):
    iid = rev = None
    if b.get('item') is not None:
        iid = num(b['item'])
        r = one(c, 'SELECT uid FROM items WHERE id=?', iid)
        other = r['uid'] if r else 0
    elif b.get('review') is not None:
        rev = num(b['review'])
        r = one(c, 'SELECT author FROM reviews WHERE id=?', rev)
        other = r['author'] if r else 0
    else:
        other = num(b.get('user', ''))
    if other == me['id'] or not one(c, 'SELECT 1 FROM users WHERE id=?', other):
        raise Err(400, '신고할 수 없는 대상입니다.')
    limit(c, 'report:%d' % me['id'], 20, 86400)
    c.execute('INSERT INTO reports(uid,other,item,reason,text,created,snap,review) VALUES(?,?,?,?,?,?,?,?)',
              (me['id'], other, iid, pick(b, 'reason', REASONS, '신고 이유'), text(b, 'text', '자세한 내용', 2000, 0, True), now(), snap(c, iid, rev), rev))
    if b.get('block') is True:
        c.execute('INSERT OR IGNORE INTO blocks VALUES(?,?)', (me['id'], other))
    return {}


def api_export(h, c, me, q):
    h.download = 'my-data.json'
    u = me['id']
    return {'회원': {k: me[k] for k in ('email', 'name', 'area', 'langs', 'agreed', 'created')},
            '물건': [dict(r) for r in rows(c, 'SELECT id,title,price,cat,area,descr,status,created FROM items WHERE uid=? AND removed=0', u)],
            '보낸 메시지': [dict(r) for r in rows(c, 'SELECT thread,text,created FROM messages WHERE uid=?', u)],
            '쓴 후기': [dict(r) for r in rows(c, 'SELECT item,score,text,created FROM reviews WHERE author=?', u)],
            '찜': [r['item'] for r in rows(c, 'SELECT item FROM likes WHERE uid=?', u)],
            '의사 후기': [dict(name=r['name'], kind=r['kind'], fee=r['fee'], text=r['text'], agreed=r['agreed'], **json.loads(r['data'])) for r in rows(c, 'SELECT v.*, d.name FROM visits v JOIN doctors d ON d.id=v.doctor WHERE v.uid=?', u)],
            '의사 정보 알림': [dict(r) for r in rows(c, 'SELECT reason,text,created FROM docnotes WHERE uid=?', u)],
            '신고': [dict(r) for r in rows(c, 'SELECT reason,text,created FROM reports WHERE uid=?', u)]}


def api_leave(h, c, me, b):
    u = me['id']
    if me['admin']:
        raise Err(400, '운영자 계정은 바로 탈퇴할 수 없습니다. 운영자 권한을 먼저 빼 주세요.')
    if me['banned'] > now():  # 정지를 피해 다시 가입하지 못하게 이메일을 알아볼 수 없는 값으로만 남깁니다.
        c.execute('INSERT OR REPLACE INTO barred VALUES(?,?)', (sha(me['email']), me['banned']))
    c.execute('DELETE FROM barred WHERE until<?', (now(),))
    for r in rows(c, 'SELECT id FROM items WHERE uid=? AND removed=0', u):
        remove_item(c, r['id'])
    drop_photos(c, [r['id'] for r in rows(c, 'SELECT id FROM photos WHERE uid=?', u)])
    for r in rows(c, 'SELECT id, doctor FROM visits WHERE uid=?', u):  # 건강과 관련될 수 있어 이름만 지우지 않고 모두 지웁니다.
        drop_visit(c, r['id'], r['doctor'])
    c.execute("UPDATE docnotes SET uid=0, text='' WHERE uid=?", (u,))
    for t in ('likes', 'sessions', 'blocks'):
        c.execute('DELETE FROM %s WHERE uid=?' % t, (u,))
    c.execute('UPDATE threads SET meet_at=NULL, meet_place=NULL, meet_by=NULL, meet_ok=0 WHERE buyer=? OR seller=?', (u, u))
    c.execute("UPDATE users SET email=NULL, name='탈퇴한 회원', area='', langs='', deleted=1 WHERE id=?", (u,))
    h.cookie = 'sid=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'
    return {}


# ---- 채팅 ----
def get_thread(c, me, tid):
    t = one(c, 'SELECT * FROM threads WHERE id=? AND (buyer=? OR seller=?)', tid, me['id'], me['id'])
    if not t:
        raise Err(404, '없는 대화입니다.')
    return t


def other_of(t, me):
    return t['seller'] if t['buyer'] == me['id'] else t['buyer']


def shut(c, me, other):
    """메시지를 보낼 수 없는 이유. 없으면 빈 글자."""
    o = one(c, 'SELECT deleted, banned FROM users WHERE id=?', other)
    if o['deleted']:
        return '탈퇴한 회원에게는 메시지를 보낼 수 없습니다.'
    if me['banned'] > now():
        return '이용이 정지되어 메시지를 보낼 수 없습니다.'
    if o['banned'] > now():
        return '이용이 정지된 회원입니다. 아직 만나지 않았다면 돈을 보내지 마세요.'
    if one(c, 'SELECT 1 FROM blocks WHERE uid=? AND other=?', me['id'], other):
        return '차단한 회원입니다. 계정에서 차단을 풀 수 있습니다.'
    if one(c, 'SELECT 1 FROM blocks WHERE uid=? AND other=?', other, me['id']):
        return '이 회원에게는 메시지를 보낼 수 없습니다.'
    return ''


def can_talk(c, me, tid):
    t = get_thread(c, me, tid)
    why = shut(c, me, other_of(t, me))
    if why:
        raise Err(403, why)
    return t


def api_open(h, c, me, b):
    r = get_item(c, me, num(b.get('item', '')))
    if r['uid'] == me['id']:
        raise Err(400, '내가 올린 물건입니다.')
    c.execute('INSERT OR IGNORE INTO threads(item,buyer,seller) VALUES(?,?,?)', (r['id'], me['id'], r['uid']))
    return {'id': one(c, 'SELECT id FROM threads WHERE item=? AND buyer=?', r['id'], me['id'])['id']}


def api_threads(h, c, me, q):
    u, out = me['id'], []
    for t in rows(c, '''SELECT t.*, i.title, i.status, i.removed, %s, m.text last, m.sys, m.created at,
        (SELECT count(*) FROM messages x WHERE x.thread=t.id AND x.uid<>? AND x.id>CASE WHEN t.buyer=? THEN t.read_b ELSE t.read_s END) unread
        FROM threads t JOIN items i ON i.id=t.item JOIN messages m ON m.id=(SELECT max(id) FROM messages WHERE thread=t.id)
        WHERE t.buyer=? OR t.seller=? ORDER BY m.id DESC LIMIT 200''' % FIRST, u, u, u, u):
        out.append({'id': t['id'], 'title': t['title'], 'photo': t['photo'], 'last': t['last'], 'sys': t['sys'], 'at': t['at'], 'unread': t['unread'],
                    'name': one(c, 'SELECT name FROM users WHERE id=?', other_of(t, me))['name']})
    return {'threads': out}


def api_thread(h, c, me, q, tid):
    t = get_thread(c, me, tid)
    other = other_of(t, me)
    i = one(c, 'SELECT i.*, %s FROM items i WHERE i.id=?' % FIRST, t['item'])
    ms = rows(c, 'SELECT * FROM (SELECT * FROM messages WHERE thread=? AND id>? ORDER BY id DESC LIMIT 300) ORDER BY id', tid, num(q.get('after', '0')))
    if ms:
        k = 'read_b' if t['buyer'] == me['id'] else 'read_s'
        with WRITE:
            c.execute('UPDATE threads SET %s=max(%s,?) WHERE id=?' % (k, k), (ms[-1]['id'], tid))
            c.commit()
    return {'item': dict(card(i), removed=bool(i['removed'])), 'other': person(c, other), 'shut': shut(c, me, other), 'review': i['buyer'] == t['buyer'] and bool(deal(c, me, i['id'])),
            'meet': {'at': t['meet_at'], 'place': t['meet_place'], 'mine': t['meet_by'] == me['id'], 'ok': bool(t['meet_ok'])} if t['meet_at'] else None,
            'messages': [{'id': m['id'], 'mine': m['uid'] == me['id'], 'text': m['text'], 'sys': m['sys'], 'at': m['created']} for m in ms]}


def say(c, me, tid, s, auto=0):
    c.execute('INSERT INTO messages(thread,uid,text,created,sys) VALUES(?,?,?,?,?)', (tid, me['id'], s, now(), auto))


def api_say(h, c, me, b, tid):
    can_talk(c, me, tid)
    s = text(b, 'text', '메시지', 1000, 1, True)
    limit(c, 'say:%d' % me['id'], 30, 60)
    say(c, me, tid, s)
    return {}


def api_meet(h, c, me, b, tid):
    t, do = can_talk(c, me, tid), b.get('do')
    if do == 'ask':
        at = str(b.get('at', ''))
        try:
            when = time.mktime(time.strptime(at, '%Y-%m-%dT%H:%M'))
        except (ValueError, OverflowError):
            raise Err(400, '날짜와 시간을 골라 주세요.')
        if when < time.time():
            raise Err(400, '지난 시간으로는 약속할 수 없습니다.')
        place = text(b, 'place', '만날 곳', 80, 2)
        c.execute('UPDATE threads SET meet_at=?,meet_place=?,meet_by=?,meet_ok=0 WHERE id=?', (at, place, me['id'], tid))
        say(c, me, tid, '약속을 제안했습니다.', 1)
    elif do == 'ok':
        # 화면에서 본 내용 그대로일 때만 확정합니다.
        if not t['meet_at'] or t['meet_by'] == me['id'] or t['meet_ok'] or b.get('at') != t['meet_at'] or b.get('place') != t['meet_place']:
            raise Err(409, '약속 내용이 바뀌었습니다. 다시 확인해 주세요.')
        c.execute('UPDATE threads SET meet_ok=1 WHERE id=?', (tid,))
        say(c, me, tid, '약속을 확정했습니다.', 1)
    elif do == 'no':
        if t['meet_at']:
            c.execute('UPDATE threads SET meet_at=NULL,meet_place=NULL,meet_by=NULL,meet_ok=0 WHERE id=?', (tid,))
            say(c, me, tid, '약속을 취소했습니다.', 1)
    else:
        raise Err(400, '다시 시도해 주세요.')
    return {}


# ---- 이의 제기와 처리 결과 ----
def api_appeal(h, c, me, b):
    iid = rev = None
    if b.get('review') is not None:
        rev = num(b['review'])
        if not one(c, 'SELECT 1 FROM reviews WHERE id=? AND author=? AND hidden=1', rev, me['id']):
            raise Err(400, '숨겨진 내 후기에만 이의를 낼 수 있습니다.')
    elif b.get('item') is not None:
        iid = num(b['item'])
        if not one(c, 'SELECT 1 FROM items WHERE id=? AND uid=? AND hidden=1 AND removed=0', iid, me['id']):
            raise Err(400, '숨겨진 내 물건에만 이의를 낼 수 있습니다.')
    elif me['banned'] <= now():
        raise Err(400, '이용이 정지된 상태가 아닙니다.')
    if one(c, 'SELECT 1 FROM reports WHERE uid=? AND other=uid AND done=0 AND item IS ? AND review IS ?', me['id'], iid, rev):
        raise Err(400, '이미 보낸 이의를 확인하고 있습니다.')
    limit(c, 'appeal:%d' % me['id'], 5, 86400)
    c.execute('INSERT INTO reports(uid,other,item,reason,text,created,snap,review) VALUES(?,?,?,?,?,?,?,?)',
              (me['id'], me['id'], iid, '이의 제기', text(b, 'text', '이유', 2000, 5, True), now(), snap(c, iid, rev), rev))
    return {}


def api_sent(h, c, me, q):
    """내가 보낸 신고의 처리 상태. 상대에게 어떤 조치를 했는지는 알리지 않습니다."""
    return {'reports': [{'reason': r['reason'], 'at': r['created'], 'done': bool(r['done']), 'title': r['title'],
                         'answer': r['answer'] if r['uid'] == r['other'] else ''}
                        for r in rows(c, 'SELECT r.*, i.title FROM reports r LEFT JOIN items i ON i.id=r.item WHERE r.uid=? ORDER BY r.id DESC LIMIT 20', me['id'])]}


# ---- 다녀온 의사 ----
# 어느 과에 갔는지만으로도 건강 정보가 될 수 있습니다. 그래서 누가 썼는지는 다른 회원에게도 운영자 화면에도 내보내지 않습니다.
def halves():
    """다녀온 때는 반년 단위로만 받습니다. 날짜가 자세하면 누구인지 짐작할 수 있습니다."""
    t, out = time.localtime(), []
    y, n = t.tm_year, 1 if t.tm_mon < 7 else 2
    for _ in range(4):
        out.append('%d-%d' % (y, n))
        y, n = (y, 1) if n == 2 else (y - 1, 2)
    return out + ['0']


def doc_path(v):
    """붙여 넣은 글에서 닥터립 의사 페이지 주소만 꺼냅니다. 주소를 대신 열어 보지는 않습니다."""
    m = re.search(r'https?://(?:www\.)?doctolib\.fr/([a-z0-9-]{2,80})/([a-z0-9-]{2,80})/([a-z0-9-]{2,120})(?![a-z0-9-])', str(v)[:3000], re.ASCII | re.I)
    if not m or m.group(1).lower() in ('search', 'account', 'booking', 'appointments', 'sessions'):
        raise Err(400, '닥터립 의사 페이지의 주소를 찾지 못했습니다. 의사 이름이 나오는 페이지의 주소를 넣어 주세요.')
    return '/' + '/'.join(x.lower() for x in m.groups())


def api_doc_find(h, c, me, b):
    p = doc_path(b.get('url', ''))
    d = one(c, 'SELECT id, hidden FROM doctors WHERE path=?', p)
    if d and d['hidden']:
        raise Err(400, '운영자가 숨긴 의사라 등록할 수 없습니다.')
    spec, city, name = p[1:].split('/')
    if name.endswith('-' + city):
        name = name[:-len(city) - 1]
    return {'id': d['id'] if d else None, 'url': 'https://www.doctolib.fr' + p, 'name': name.replace('-', ' ').title(), 'spec': next((SPECS[n] for k, n in SLUGS if spec.startswith(k)), '')}


def many(b, key, options, label, low=0):
    v = b.get(key)
    if not isinstance(v, list) or any(x not in options for x in v) or len(v) < low:
        raise Err(400, josa(label, '을', '를') + ' 골라 주세요.')
    return [x for x in options if x in v]


def doc_entry(b):
    """후기는 정해진 항목에서 고릅니다. page: 예약 페이지만 확인, visit: 직접 다녀옴"""
    kind = pick(b, 'kind', ('page', 'visit'), '입력 종류')
    fee = None if str(b.get('fee', '')).strip() == '' else cents(b['fee'])
    if kind == 'page':
        return kind, fee, {'newp': pick(b, 'newp', NEWP, '새 환자 여부')}, ''
    d = {'when': pick(b, 'when', halves(), '다녀온 때'), 'type': pick(b, 'type', TYPES, '방문 종류'), 'wait': pick(b, 'wait', WAITS, '예약까지 걸린 기간'),
         'talks': many(b, 'talks', TALKS, '진료받은 언어', 1), 'points': many(b, 'points', GOOD + BAD, '겪은 일'), 'again': pick(b, 'again', AGAIN, '다시 갈지')}
    t = text(b, 'text', '한마디', 200, 0, True)
    if b.get('agree') is not True:
        raise Err(400, '안내를 읽고 동의해 주세요.')
    return kind, fee, d, t


def save_visit(c, me, did, b):
    limit(c, 'doc:%d' % me['id'], 30, 86400)
    kind, fee, d, t = doc_entry(b)
    old = one(c, 'SELECT id, hidden FROM visits WHERE doctor=? AND uid=? AND kind=?', did, me['id'], kind)
    if old and old['hidden']:
        raise Err(400, '운영자가 숨긴 후기는 고칠 수 없습니다. 이의를 내 주세요.')
    a = (fee, json.dumps(d, ensure_ascii=False), t, now())
    if old:
        c.execute('UPDATE visits SET fee=?, data=?, text=?, agreed=? WHERE id=?', a + (old['id'],))
    else:
        c.execute('INSERT INTO visits(fee,data,text,agreed,doctor,uid,kind) VALUES(?,?,?,?,?,?,?)', a + (did, me['id'], kind))


def drop_visit(c, vid, did):
    c.execute('DELETE FROM visits WHERE id=?', (vid,))
    c.execute('DELETE FROM docnotes WHERE visit=?', (vid,))
    if not one(c, 'SELECT 1 FROM visits WHERE doctor=?', did):  # 남은 후기가 없으면 의사 정보도 남기지 않습니다. 운영자가 숨긴 의사는 다시 올라오지 않게 둡니다.
        c.execute('DELETE FROM doctors WHERE id=? AND hidden=0', (did,))


def get_doc(c, did):
    d = one(c, 'SELECT * FROM doctors WHERE id=? AND hidden=0', did)
    if not d:
        raise Err(404, '없거나 숨겨진 의사입니다.')
    return d


def doc_card(d, v):
    """v: 이 의사의 보이는 후기들"""
    vis, pages = [x for x in v if x['kind'] == 'visit'], [x for x in v if x['kind'] == 'page']
    data = [json.loads(x['data']) for x in vis]
    first = [x['fee'] for x, y in zip(vis, data) if x['fee'] is not None and y['type'] == '첫 진료']
    fees = first or [x['fee'] for x in pages if x['fee'] is not None]
    return {'id': d['id'], 'name': d['name'], 'spec': d['spec'], 'area': d['area'], 'sector': d['sector'], 'url': 'https://www.doctolib.fr' + d['path'], 'visits': len(vis), 'pages': len(pages),
            'yes': sum(y['again'] == AGAIN[0] for y in data), 'no': sum(y['again'] == AGAIN[2] for y in data), 'talks': [t for t in TALKS if any(t in y['talks'] for y in data)],
            'fee': [min(fees), max(fees)] if fees else None, 'paid': bool(first)}


SHOWN = 'SELECT v.* FROM visits v JOIN users u ON u.id=v.uid WHERE v.hidden=0 AND u.banned<=?'


def api_docs(h, c, me, q):
    w, a = 'hidden=0', []
    for k in ('spec', 'area'):
        if q.get(k):
            w += ' AND %s=?' % k
            a.append(q[k])
    by = {}
    for v in rows(c, SHOWN, now()):
        by.setdefault(v['doctor'], []).append(v)
    out = [doc_card(d, by[d['id']]) for d in rows(c, 'SELECT * FROM doctors WHERE ' + w, *a) if d['id'] in by]
    if q.get('talk'):
        out = [d for d in out if q['talk'] in d['talks']]
    # 다시 가겠다는 사람이 많은 순서. 다녀온 사람이 없는 의사는 뒤에 둡니다.
    out.sort(key=lambda d: (not d['visits'], d['no'] - d['yes'], -d['visits'], -d['id']))
    return {'doctors': out[:200], 'all': bool(by)}


def api_doc(h, c, me, q, did):
    d, m = get_doc(c, did), me['id'] if me else 0
    v = rows(c, SHOWN + ' AND v.doctor=? ORDER BY v.id DESC', now(), did)
    see = [x for x in v if x['uid'] != m] + rows(c, 'SELECT * FROM visits WHERE doctor=? AND uid=?', did, m)
    if not see:
        raise Err(404, '없거나 숨겨진 의사입니다.')
    see.sort(key=lambda x: (x['uid'] != m, -x['id']))
    return dict(doc_card(d, v), list=[dict(json.loads(x['data']), id=x['id'], kind=x['kind'], fee=x['fee'], text=x['text'], mine=x['uid'] == m, hidden=x['hide_reason'] if x['hidden'] else None) for x in see])


def api_doc_add(h, c, me, b):
    p = doc_path(b.get('url', ''))
    d = one(c, 'SELECT id, hidden FROM doctors WHERE path=?', p)
    if d and d['hidden']:
        raise Err(400, '운영자가 숨긴 의사라 등록할 수 없습니다.')
    did = d['id'] if d else None
    if not did:
        if b.get('seen') is not True:
            raise Err(400, '예약 페이지를 열어 의사 이름이 맞는지 확인해 주세요.')
        did = c.execute('INSERT INTO doctors(path,name,spec,area,sector,created) VALUES(?,?,?,?,?,?)', (p, text(b, 'name', '의사 이름', 80, 2), pick(b, 'spec', SPECS, '진료 과목'),
                        pick(b, 'area', AREAS, '동네'), pick(b, 'sector', SECTORS, '섹터'), now())).lastrowid
    save_visit(c, me, did, b)
    return {'id': did}


def api_doc_visit(h, c, me, b, did):
    get_doc(c, did)
    save_visit(c, me, did, b)
    return {}


def api_doc_drop(h, c, me, b, vid):
    v = one(c, 'SELECT id, doctor FROM visits WHERE id=? AND uid=?', vid, me['id'])
    if not v:
        raise Err(404, '내가 쓴 후기가 아닙니다.')
    drop_visit(c, v['id'], v['doctor'])
    return {'left': bool(one(c, 'SELECT 1 FROM doctors WHERE id=?', v['doctor']))}


def api_doc_note(h, c, me, b, did):
    """틀린 정보나 문제 있는 후기를 운영자에게 알립니다. 숨겨진 내 후기에는 이의를 냅니다."""
    get_doc(c, did)
    vid, reason = None, None
    if b.get('visit') is not None:
        vid = num(b['visit'])
        v = one(c, 'SELECT uid, hidden FROM visits WHERE id=? AND doctor=?', vid, did)
        if not v or (v['uid'] == me['id']) != bool(v['hidden']):
            raise Err(400, '신고할 수 없는 대상입니다.')
        if v['hidden']:
            reason = '이의 제기'
    if one(c, 'SELECT 1 FROM docnotes WHERE doctor=? AND visit IS ? AND uid=? AND done=0', did, vid, me['id']):
        raise Err(400, '이미 보낸 내용을 확인하고 있습니다.')
    limit(c, 'docnote:%d' % me['id'], 20, 86400)
    c.execute('INSERT INTO docnotes(doctor,visit,uid,reason,text,created) VALUES(?,?,?,?,?,?)', (did, vid, me['id'], reason or pick(b, 'reason', DOC_REASONS, '이유'), text(b, 'text', '자세한 내용', 1000, 0, True), now()))
    return {}


# ---- 운영자 ----
def adm_docs(h, c, me, q):
    """알려 온 사람과 후기를 쓴 사람은 운영자에게도 보여 주지 않습니다."""
    out = []
    for n in rows(c, 'SELECT n.*, d.name, d.path, d.hidden gone FROM docnotes n JOIN doctors d ON d.id=n.doctor WHERE n.done=0 ORDER BY n.id LIMIT 200'):
        v = one(c, 'SELECT kind, fee, data, text, hidden FROM visits WHERE id=?', n['visit']) if n['visit'] else None
        out.append({'id': n['id'], 'doctor': n['doctor'], 'name': n['name'], 'url': 'https://www.doctolib.fr' + n['path'], 'gone': bool(n['gone']), 'reason': n['reason'], 'text': n['text'], 'at': n['created'],
                    'visit': dict(json.loads(v['data']), kind=v['kind'], fee=v['fee'], text=v['text'], hidden=bool(v['hidden'])) if v else None})
    return {'notes': out, 'hidden': [dict(r) for r in rows(c, 'SELECT id, name FROM doctors WHERE hidden=1 ORDER BY id DESC LIMIT 200')]}


def adm_docnote(h, c, me, b, nid):
    n = one(c, 'SELECT * FROM docnotes WHERE id=? AND done=0', nid)
    if not n:
        raise Err(404, '없거나 이미 처리한 내용입니다.')
    do = pick(b, 'do', ('none', 'visit', 'doctor', 'undo'), '조치')
    reason = text(b, 'reason', '이유', 500, 5, True) if do != 'none' else ''
    name = one(c, 'SELECT name FROM doctors WHERE id=?', n['doctor'])['name']
    if do in ('visit', 'undo'):
        if not n['visit']:
            raise Err(400, '숨길 후기가 없습니다.')
        c.execute('UPDATE visits SET hidden=?, hide_reason=? WHERE id=?', (int(do == 'visit'), reason if do == 'visit' else '', n['visit']))
    if do == 'doctor':
        c.execute('UPDATE doctors SET hidden=1 WHERE id=?', (n['doctor'],))
    note(c, me, {'none': '의사 정보 확인, 조치하지 않음', 'visit': '의사 후기를 가림', 'undo': '의사 후기를 다시 보임', 'doctor': '의사를 목록에서 가림'}[do] + ': ' + name, None, None, None, reason)
    c.execute('UPDATE docnotes SET done=1 WHERE id=?', (nid,))
    return {}


def adm_doc_show(h, c, me, b, did):
    d = one(c, 'SELECT name FROM doctors WHERE id=? AND hidden=1', did)
    if not d:
        raise Err(404, '숨긴 의사가 아닙니다.')
    c.execute('UPDATE doctors SET hidden=0 WHERE id=?', (did,))
    note(c, me, '의사를 목록에 다시 보임: ' + d['name'])
    return {}


def note(c, me, what, other=None, item=None, report=None, reason=''):
    c.execute('INSERT INTO log(admin,what,other,item,report,reason,created) VALUES(?,?,?,?,?,?,?)', (me['id'], what, other, item, report, reason, now()))


def set_hidden(c, me, iid, on, reason, rid=None):
    r = one(c, 'SELECT uid FROM items WHERE id=? AND removed=0', iid)
    if not r:
        raise Err(404, '이미 지워진 글입니다.')
    c.execute('UPDATE items SET hidden=?, hide_reason=? WHERE id=?', (int(on), reason if on else '', iid))
    note(c, me, '글 숨김' if on else '글 숨김 해제', r['uid'], iid, rid, reason)


def set_ban(c, me, uid, days, reason, rid=None):
    u = one(c, 'SELECT admin, deleted FROM users WHERE id=?', uid)
    if not u or u['deleted']:
        raise Err(404, '탈퇴했거나 없는 회원입니다.')
    if u['admin']:
        raise Err(400, '운영자는 정지할 수 없습니다.')
    c.execute('UPDATE users SET banned=?, ban_reason=? WHERE id=?', (0 if not days else FOREVER if days < 0 else now() + days * 86400, reason if days else '', uid))
    note(c, me, '정지 해제' if not days else '기한 없이 정지' if days < 0 else '%d일 정지' % days, uid, None, rid, reason)


def hide_review(c, me, rev, on, reason, rid=None):
    r = one(c, 'SELECT author, item FROM reviews WHERE id=?', rev)
    c.execute('UPDATE reviews SET hidden=?, hide_reason=? WHERE id=?', (int(on), reason if on else '', rev))
    note(c, me, '후기 숨김' if on else '후기 숨김 해제', r['author'], r['item'], rid, reason)


def days_of(b):
    v = b.get('days', 0)
    if isinstance(v, bool) or v not in (0, 7, 30, -1):
        raise Err(400, '정지 기간을 다시 골라 주세요.')
    return v


def name_of(c, uid):
    u = one(c, 'SELECT name FROM users WHERE id=?', uid) if uid else None
    return u['name'] if u else ''


def adm_reports(h, c, me, q):
    done = 1 if q.get('done') else 0
    r = rows(c, 'SELECT r.*, i.title FROM reports r LEFT JOIN items i ON i.id=r.item WHERE r.done=? ORDER BY r.id %s LIMIT 200' % ('DESC' if done else ''), done)
    return {'reports': [{'id': x['id'], 'reason': x['reason'], 'at': x['created'], 'title': x['title'], 'name': name_of(c, x['other']), 'appeal': x['uid'] == x['other'], 'review': bool(x['review']), 'result': x['result']} for x in r]}


def report_of(c, rid):
    r = one(c, 'SELECT * FROM reports WHERE id=?', rid)
    if not r:
        raise Err(404, '없는 신고입니다.')
    return r


SAME = 'done=0 AND uid<>other AND id<>? AND other=? AND item IS ? AND review IS ?'


def adm_report(h, c, me, q, rid):
    r = report_of(c, rid)
    i = one(c, 'SELECT hidden, hide_reason, removed FROM items WHERE id=?', r['item']) if r['item'] else None
    v = one(c, 'SELECT hidden FROM reviews WHERE id=?', r['review']) if r['review'] else None
    return {'review': dict(v) if v else None, 'id': rid, 'reason': r['reason'], 'text': r['text'], 'at': r['created'], 'done': bool(r['done']), 'result': r['result'], 'answer': r['answer'], 'appeal': r['uid'] == r['other'],
            'snap': json.loads(r['snap']) if r['snap'] else None, 'item': dict(i, id=r['item']) if i else None, 'from': {'id': r['uid'], 'name': name_of(c, r['uid'])}, 'about': adm_person(c, r['other']),
            'same': one(c, 'SELECT count(*) n FROM reports WHERE ' + SAME, rid, r['other'], r['item'], r['review'])['n'],
            'talked': r['uid'] != r['other'] and bool(one(c, 'SELECT 1 FROM threads t JOIN messages m ON m.thread=t.id WHERE (buyer=? AND seller=?) OR (buyer=? AND seller=?)', r['uid'], r['other'], r['other'], r['uid']))}


def adm_chat(h, c, me, b, rid):
    """신고한 사람과 신고된 사람의 대화만, 신고한 때까지만 봅니다. 볼 때마다 기록이 남습니다."""
    r = report_of(c, rid)
    if r['uid'] == r['other']:
        raise Err(400, '볼 대화가 없습니다.')
    note(c, me, '대화 열람', r['other'], r['item'], rid)
    m = rows(c, """SELECT m.uid, m.text, m.created, i.title FROM messages m JOIN threads t ON t.id=m.thread JOIN items i ON i.id=t.item
        WHERE ((t.buyer=? AND t.seller=?) OR (t.buyer=? AND t.seller=?)) AND m.created<=? ORDER BY m.id DESC LIMIT 200""", r['uid'], r['other'], r['other'], r['uid'], r['created'])
    return {'messages': [{'name': name_of(c, x['uid']), 'about': x['uid'] == r['other'], 'text': x['text'], 'at': x['created'], 'title': x['title']} for x in reversed(m)]}


def adm_resolve(h, c, me, b, rid):
    r = report_of(c, rid)
    if r['done']:
        raise Err(409, '이미 처리한 신고입니다.')
    if r['other'] == me['id']:
        raise Err(403, '나에 대한 신고는 다른 운영자가 처리해야 합니다.')
    answer = ''
    if r['uid'] == r['other']:
        answer, undo = text(b, 'reason', '답변', 500, 5, True), b.get('undo') is True
        if undo:
            if r['review']:
                hide_review(c, me, r['review'], False, answer, rid)
            elif r['item']:
                set_hidden(c, me, r['item'], False, answer, rid)
            else:
                set_ban(c, me, r['other'], 0, answer, rid)
        result = '조치를 풀었습니다' if undo else '조치를 유지했습니다'
    else:
        hide, days = b.get('hide') is True, days_of(b)
        reason = text(b, 'reason', '회원에게 보일 이유', 500, 5, True) if hide or days else ''
        if hide:
            if r['review']:
                hide_review(c, me, r['review'], True, reason, rid)
            elif r['item']:
                set_hidden(c, me, r['item'], True, reason, rid)
            else:
                raise Err(400, '숨길 글이 없는 신고입니다.')
        if days:
            set_ban(c, me, r['other'], days, reason, rid)
        result = ', '.join(x for x in ('글 숨김' if hide else '', '' if not days else '기한 없이 정지' if days < 0 else '%d일 정지' % days) if x) or '조치하지 않음'
        if b.get('same') is True:
            c.execute('UPDATE reports SET done=1, result=? WHERE ' + SAME, (result, rid, r['other'], r['item'], r['review']))
    c.execute('UPDATE reports SET done=1, result=?, answer=? WHERE id=?', (result, answer, rid))
    note(c, me, '신고 처리: ' + result, r['other'], r['item'], rid)
    return {}


def adm_hide(h, c, me, b, iid):
    on = b.get('on') is True
    set_hidden(c, me, iid, on, text(b, 'reason', '이유', 500, 5, True))
    return {}


def adm_ban(h, c, me, b, uid):
    if uid == me['id']:
        raise Err(400, '나를 정지할 수 없습니다.')
    set_ban(c, me, uid, days_of(b), text(b, 'reason', '이유', 500, 5, True))
    return {}


def adm_person(c, uid):
    u = one(c, 'SELECT * FROM users WHERE id=?', uid)
    if not u:
        raise Err(404, '없는 회원입니다.')
    return {'id': uid, 'name': u['name'], 'email': u['email'], 'area': u['area'], 'since': u['created'], 'gone': bool(u['deleted']), 'admin': bool(u['admin']),
            'ban': {'until': u['banned'], 'forever': u['banned'] >= FOREVER, 'reason': u['ban_reason']} if u['banned'] > now() else None,
            'reported': one(c, 'SELECT count(*) n FROM reports WHERE other=? AND uid<>other', uid)['n'], 'hits': one(c, "SELECT count(*) n FROM log WHERE other=? AND (what IN ('글 숨김', '후기 숨김') OR what LIKE '%정지')", uid)['n']}


def adm_users(h, c, me, q):
    w = '%' + re.sub(r'([!%_])', r'!\1', q.get('q', '').strip()[:100]) + '%'
    r = rows(c, "SELECT id FROM users WHERE deleted=0 AND (name LIKE ? ESCAPE '!' OR email LIKE ? ESCAPE '!') ORDER BY banned>? DESC, id DESC LIMIT 50", w, w, now())
    return {'users': [adm_person(c, x['id']) for x in r]}


def adm_user(h, c, me, q, uid):
    return dict(adm_person(c, uid), items=[dict(card(r), hidden=r['hide_reason'] if r['hidden'] else None) for r in rows(c, 'SELECT i.*, %s FROM items i WHERE i.uid=? AND i.removed=0 ORDER BY i.id DESC LIMIT 100' % FIRST, uid)])


def adm_log(h, c, me, q):
    return {'log': [{'id': r['id'], 'admin': name_of(c, r['admin']), 'what': r['what'], 'name': name_of(c, r['other']), 'title': r['title'], 'report': r['report'], 'reason': r['reason'], 'at': r['created']}
                    for r in rows(c, 'SELECT l.*, i.title FROM log l LEFT JOIN items i ON i.id=l.item ORDER BY l.id DESC LIMIT 200')]}


# 정지된 회원도 할 수 있는 일
WHILE_BANNED = (api_logout, api_leave, api_appeal, api_block, api_doc_drop)
# (방법, 주소, 함수, 0 누구나 / 1 로그인 / 2 운영자)
ROUTES = [(m, re.compile('^' + p + '$', re.ASCII), f, a) for m, p, f, a in [
    ('GET', '/api/me', api_me, 0), ('POST', '/api/code', api_code, 0), ('POST', '/api/login', api_login, 0), ('POST', '/api/join', api_join, 0),
    ('POST', '/api/logout', api_logout, 1), ('GET', '/api/items', api_items, 0), ('POST', '/api/items', api_post, 1),
    ('GET', r'/api/items/(\d{1,15})', api_item, 0), ('POST', r'/api/items/(\d{1,15})', api_edit, 1), ('POST', r'/api/items/(\d{1,15})/status', api_status, 1),
    ('GET', r'/api/items/(\d{1,15})/partners', api_partners, 1), ('GET', r'/api/items/(\d{1,15})/review', api_deal, 1), ('POST', r'/api/items/(\d{1,15})/review', api_review, 1),
    ('POST', r'/api/items/(\d{1,15})/delete', api_delete, 1), ('POST', r'/api/items/(\d{1,15})/like', api_like, 1), ('POST', '/api/photos', api_photo, 1),
    ('GET', '/api/mine', api_mine, 1), ('GET', r'/api/users/(\d{1,15})', api_user, 0), ('POST', r'/api/users/(\d{1,15})/block', api_block, 1),
    ('GET', '/api/blocks', api_blocks, 1), ('POST', '/api/profile', api_profile, 1), ('POST', '/api/report', api_report, 1),
    ('GET', '/api/export', api_export, 1), ('POST', '/api/leave', api_leave, 1), ('GET', '/api/threads', api_threads, 1), ('POST', '/api/threads', api_open, 1),
    ('GET', r'/api/threads/(\d{1,15})', api_thread, 1), ('GET', '/api/sent', api_sent, 1), ('POST', '/api/appeal', api_appeal, 1), ('POST', r'/api/threads/(\d{1,15})/messages', api_say, 1), ('POST', r'/api/threads/(\d{1,15})/meet', api_meet, 1),
    ('GET', '/api/admin/reports', adm_reports, 2), ('GET', r'/api/admin/reports/(\d{1,15})', adm_report, 2), ('POST', r'/api/admin/reports/(\d{1,15})/chat', adm_chat, 2),
    ('POST', r'/api/admin/reports/(\d{1,15})/resolve', adm_resolve, 2), ('POST', r'/api/admin/items/(\d{1,15})/hide', adm_hide, 2), ('POST', r'/api/admin/users/(\d{1,15})/ban', adm_ban, 2),
    ('GET', '/api/admin/users', adm_users, 2), ('GET', r'/api/admin/users/(\d{1,15})', adm_user, 2), ('GET', '/api/admin/log', adm_log, 2),
    ('GET', '/api/doctors', api_docs, 0), ('POST', '/api/doctors', api_doc_add, 1), ('POST', '/api/doctors/find', api_doc_find, 1), ('GET', r'/api/doctors/(\d{1,15})', api_doc, 0),
    ('POST', r'/api/doctors/(\d{1,15})/visit', api_doc_visit, 1), ('POST', r'/api/doctors/(\d{1,15})/note', api_doc_note, 1), ('POST', r'/api/visits/(\d{1,15})/delete', api_doc_drop, 1),
    ('GET', '/api/admin/doctors', adm_docs, 2), ('POST', r'/api/admin/docnotes/(\d{1,15})', adm_docnote, 2), ('POST', r'/api/admin/doctors/(\d{1,15})/show', adm_doc_show, 2)]]


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version, timeout = 'market', '', 20
    cookie = download = None

    def log_message(self, *a):
        pass

    def sid(self):
        m = re.search(r'(?:^|;\s*)sid=([\w-]{20,64})', self.headers.get('Cookie', ''))
        return m.group(1) if m else ''

    def who(self, c):
        sid = self.sid()
        return one(c, 'SELECT u.* FROM sessions s JOIN users u ON u.id=s.uid WHERE s.hash=? AND s.expires>? AND u.deleted=0', sha(sid), now()) if sid else None

    def out(self, code, body, kind='application/json; charset=utf-8', cache='no-store'):
        self.send_response(code)
        for k, v in [('Content-Type', kind), ('Content-Length', str(len(body))), ('Cache-Control', cache), ('X-Content-Type-Options', 'nosniff'),
                     ('Referrer-Policy', 'same-origin'), ('Content-Security-Policy', "default-src 'self'; img-src 'self' blob:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")]:
            self.send_header(k, v)
        if self.cookie:
            self.send_header('Set-Cookie', self.cookie)
        if self.download and code == 200:
            self.send_header('Content-Disposition', 'attachment; filename="%s"' % self.download)
        self.end_headers()
        self.wfile.write(body)

    def json(self, code, d):
        self.out(code, json.dumps(d, ensure_ascii=False).encode())

    def body(self, path):
        photo = path == '/api/photos'
        if self.headers.get('Content-Type', '').split(';')[0].strip() != ('image/jpeg' if photo else 'application/json'):
            raise Err(415, '보낸 형식이 올바르지 않습니다.')
        n = self.headers.get('Content-Length', '')
        if not n.isdigit():
            raise Err(411, '보낸 내용이 비어 있습니다.')
        if int(n) > (MAX_PHOTO if photo else MAX_JSON):
            raise Err(413, '보낸 내용이 너무 큽니다.')
        raw = self.rfile.read(int(n))
        if photo:
            return raw
        try:
            b = json.loads(raw.decode())
        except ValueError:
            raise Err(400, '보낸 내용을 읽을 수 없습니다.')
        if not isinstance(b, dict):
            raise Err(400, '보낸 내용을 읽을 수 없습니다.')
        return b

    def run(self, method):
        c = None
        try:
            host = self.headers.get('Host', '')
            if host not in self.server.hosts:
                raise Err(403, '허용되지 않은 주소입니다.')
            if method == 'POST' and self.headers.get('Origin', 'http://' + host) != 'http://' + host:
                raise Err(403, '다른 사이트에서 보낸 요청입니다.')
            u = urlsplit(self.path)
            if method == 'GET' and u.path in STATIC:
                name, kind = STATIC[u.path]
                with open(os.path.join(HERE, 'static', name), 'rb') as f:
                    return self.out(200, f.read(), kind, 'no-cache')
            m = re.match(r'^/photo/([0-9a-f]{32})\.jpg$', u.path)
            if method == 'GET' and m:
                c = connect()
                p = one(c, 'SELECT i.uid, i.hidden FROM photos p JOIN items i ON i.id=p.item WHERE p.id=?', m.group(1))
                if p and p['hidden']:
                    me = self.who(c)
                    if not me or not (me['admin'] or me['id'] == p['uid']):
                        raise Err(404, '없는 사진입니다.')
                try:
                    with open(photo_path(m.group(1)), 'rb') as f:
                        return self.out(200, f.read(), 'image/jpeg', 'private, max-age=3600')
                except FileNotFoundError:
                    raise Err(404, '없는 사진입니다.')
            for meth, rx, fn, auth in ROUTES:
                m = rx.match(u.path)
                if meth != method or not m:
                    continue
                c = connect()
                me = self.who(c)
                if auth and not me:
                    raise Err(401, '로그인이 필요합니다.')
                if auth == 2 and not me['admin']:
                    raise Err(403, '운영자만 볼 수 있습니다.')
                args = [int(x) for x in m.groups()]
                if method == 'GET':
                    r = fn(self, c, me, {k: v[0] for k, v in parse_qs(u.query).items()}, *args)
                else:
                    b = self.body(u.path)
                    with WRITE:
                        if auth:  # 기다리는 사이 정지되었거나 로그아웃했을 수 있어 다시 봅니다.
                            me = self.who(c)
                            if not me or (auth == 2 and not me['admin']):
                                raise Err(401, '로그인이 필요합니다.')
                            if me['banned'] > now() and fn not in WHILE_BANNED:
                                raise Err(403, '이용이 정지되어 지금은 할 수 없습니다.')
                        r = fn(self, c, me, b, *args)
                        c.commit()
                return self.json(200, r)
            raise Err(404, '없는 주소입니다.')
        except Err as e:
            self.cookie = None
            self.json(e.code, {'error': e.msg})
        except (ConnectionError, TimeoutError, OSError) as e:
            if not isinstance(e, ConnectionError):
                print('통신 오류:', type(e).__name__, e, file=sys.stderr)
        except Exception as e:  # 자세한 내용은 화면에 보이지 않고 서버 기록에만 남깁니다.
            import traceback
            traceback.print_exc()
            self.cookie = None
            self.json(500, {'error': '서버에 문제가 생겼습니다. 잠시 뒤에 다시 해 주세요.'})
        finally:
            if c:
                c.close()

    def do_GET(self):
        self.run('GET')

    def do_POST(self):
        self.run('POST')


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, port):
        super().__init__(('127.0.0.1', port), Handler)
        p = self.server_address[1]
        self.hosts = {'127.0.0.1:%d' % p, 'localhost:%d' % p}


def sample():
    c = connect()
    if one(c, 'SELECT 1 FROM items LIMIT 1'):
        print('이미 물건이 있어 예시를 넣지 않았습니다.')
        return
    t, ids = now(), []
    for e, n, a, l in [('midori@example.com', '미도리 (예시)', '파리 15구', '한국어,日本語'), ('minsu@example.com', '민수 (예시)', '불로뉴', '한국어,Français')]:
        ids.append(c.execute('INSERT INTO users(email,name,area,langs,agreed,created) VALUES(?,?,?,?,?,?)', (e, n, a, l, t, t)).lastrowid)
    for k, (w, title, p, cat, area, d, b) in enumerate([
            (0, '접이식 매트리스', 2500, '가구', '파리 15구', '손님용으로 몇 번 썼습니다.', 1), (1, '미니 냉장고 90L', 7000, '가전', '불로뉴', '높이 85cm. 직접 가져가셔야 합니다.', 0),
            (1, '한국어 소설 12권', 0, '책', '불로뉴', '한꺼번에 가져가실 분께 드립니다.', 0), (1, '유아 자전거 보조바퀴 포함', 3000, '육아', '불로뉴', '4~6세용입니다.', 0),
            (0, '밥솥 5.5홉', 6000, '가전', '파리 15구', '일본에서 가져온 제품이라 변압기가 필요합니다.', 1), (0, '원목 책상과 의자', 4500, '가구', '파리 15구', '귀국 때문에 내놓습니다. 폭 120cm이고 상판에 작은 흠집이 있습니다.', 1)]):
        c.execute('INSERT INTO items(uid,title,price,cat,area,descr,bundle,created) VALUES(?,?,?,?,?,?,?,?)', (ids[w], title, p, cat, area, d, b, t - (6 - k) * 2400))
    c.commit()
    c.close()
    print('예시 회원 2명과 물건 6개를 넣었습니다.')


def grant(email, on):
    c = connect()
    e = email_of({'email': email})
    if on and not one(c, 'SELECT 1 FROM users WHERE email=?', e):
        c.execute('INSERT INTO users(email,name,area,langs,agreed,created) VALUES(?,?,?,?,?,?)', (e, '운영자', AREAS[0], LANGS[0], now(), now()))
    n = c.execute('UPDATE users SET admin=?, banned=0 WHERE email=?', (int(on), e)).rowcount
    c.commit()
    c.close()
    print(('운영자로 지정했습니다: ' if on else '운영자 권한을 뺐습니다: ') + e if n else '없는 회원입니다: ' + e)


def main():
    global DATA
    a = argparse.ArgumentParser()
    a.add_argument('--port', type=int, default=8780)
    a.add_argument('--data', default=DATA)
    a.add_argument('--sample', action='store_true')
    a.add_argument('--reports', action='store_true')
    a.add_argument('--admin')
    a.add_argument('--unadmin')
    o = a.parse_args()
    DATA = os.path.abspath(o.data)
    setup()
    if o.sample:
        sample()
    elif o.admin or o.unadmin:
        grant(o.admin or o.unadmin, bool(o.admin))
    elif o.reports:
        c = connect()
        for r in rows(c, 'SELECT r.*, u.name who, i.title FROM reports r JOIN users u ON u.id=r.other LEFT JOIN items i ON i.id=r.item ORDER BY r.id DESC'):
            print('%d | %s | %s | %s | %s | %s' % (r['id'], time.strftime('%Y-%m-%d %H:%M', time.localtime(r['created'])), r['who'], r['title'] or '-', r['reason'], r['text'].replace('\n', ' ')))
        c.close()
    else:
        s = Server(o.port)
        print('http://localhost:%d 에서 열렸습니다. 끄려면 Ctrl+C를 누르세요.' % s.server_address[1], flush=True)
        try:
            s.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
