# coding: utf-8
"""서버 자동 점검. 실행: python test_server.py  (임시 폴더를 쓰므로 실제 자료는 건드리지 않습니다.)"""
import http.client
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

EXIF = b'\xff\xe1\x00\x10Exif\x00\x00GPSSECRT'
JPG = b'\xff\xd8' + EXIF + b'\xff\xdb\x00\x04ab' + b'\xff\xda\x00\x04cd' + b'imagedata' + b'\xff\xd9' + b'trailing'


class User:
    def __init__(self, port, email=None, name='회원'):
        self.port, self.sid, self.email = port, '', email
        if email:
            s, d = self.post('code', {'email': email})
            s, d = self.post('login', {'email': email, 'code': d['dev_code']})
            s, d = self.post('join', dict(email=email, token=d['token'], name=name, area='파리 15구', langs=['한국어'], adult=True, terms=True, privacy=True))
            assert s == 200, d

    def call(self, method, path, body=None, head=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        h = {'Cookie': 'sid=' + self.sid}
        if body is not None:
            h['Content-Type'] = 'application/json'
        h.update(head or {})
        c.request(method, path, body, h)
        r = c.getresponse()
        raw = r.read()
        k = r.getheader('Set-Cookie')
        if k:
            self.sid = k.split(';')[0][4:]
            self.raw_cookie = k
        c.close()
        return r, raw

    def get(self, path):
        r, raw = self.call('GET', '/api/' + path)
        return r.status, json.loads(raw)

    def post(self, path, d, head=None):
        r, raw = self.call('POST', '/api/' + path, json.dumps(d).encode(), head)
        return r.status, json.loads(raw)

    def photo(self, data=JPG):
        r, raw = self.call('POST', '/api/photos', data, {'Content-Type': 'image/jpeg'})
        return r.status, json.loads(raw)

    def item(self, **k):
        d = dict(title='원목 책상', price='45', cat='가구', area='파리 15구', descr='튼튼합니다', photos=[])
        d.update(k)
        return self.post('items', d)


class T(unittest.TestCase):
    n = 0

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix='market_test_')
        server.DATA = cls.dir
        server.setup()
        cls.s = server.Server(0)
        cls.port = cls.s.server_address[1]
        threading.Thread(target=cls.s.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown()
        cls.s.server_close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.sql('DELETE FROM hits')

    def sql(self, q, *a):
        c = sqlite3.connect(os.path.join(self.dir, 'market.db'), timeout=10)
        r = c.execute(q, a).fetchall()
        c.commit()
        c.close()
        return r

    def user(self, name='회원'):
        T.n += 1
        return User(self.port, 'u%d@example.com' % T.n, name)

    def guest(self):
        return User(self.port)

    def test_login(self):
        u = self.user('가나')
        self.assertIn('HttpOnly', u.raw_cookie)
        self.assertIn('SameSite=Strict', u.raw_cookie)
        self.assertEqual(u.get('me')[1]['me']['name'], '가나')
        old = u.sid
        u.post('logout', {})
        u.sid = old
        self.assertIsNone(u.get('me')[1]['me'])
        code = u.post('code', {'email': u.email})[1]['dev_code']
        self.assertEqual(u.post('login', {'email': u.email, 'code': code}), (200, {'new': False}))
        self.assertEqual(u.post('login', {'email': u.email, 'code': code})[0], 400, '한 번 쓴 번호는 다시 쓸 수 없다')
        self.assertFalse(self.sql('SELECT 1 FROM sessions WHERE hash=?', u.sid), '로그인 값은 그대로 저장하지 않는다')

    def test_code_guess_and_limit(self):
        g = self.guest()
        code = g.post('code', {'email': 'x@example.com'})[1]['dev_code']
        bad = '000000' if code != '000000' else '111111'
        for _ in range(5):
            self.assertEqual(g.post('login', {'email': 'x@example.com', 'code': bad})[0], 400)
        self.assertEqual(g.post('login', {'email': 'x@example.com', 'code': code})[0], 400, '다섯 번 틀리면 맞는 번호도 막는다')
        got = [g.post('code', {'email': 'x@example.com'})[0] for _ in range(5)]
        self.assertEqual(got, [200] * 4 + [429])

    def test_join_rules(self):
        g = self.guest()
        code = g.post('code', {'email': 'j@example.com'})[1]['dev_code']
        t = g.post('login', {'email': 'j@example.com', 'code': code})[1]['token']
        ok = dict(email='j@example.com', token=t, name='나라', area='파리 1구', langs=['한국어'], adult=True, terms=True, privacy=True)
        for k, v in [('adult', False), ('name', 'a'), ('area', '서울'), ('langs', []), ('token', 'x')]:
            self.assertEqual(g.post('join', dict(ok, **{k: v}))[0], 400, k)
        self.assertEqual(g.post('join', ok)[0], 200)

    def test_needs_login(self):
        g = self.guest()
        for p in ('mine', 'threads', 'blocks', 'export', 'threads/1'):
            self.assertEqual(g.get(p)[0], 401, p)
        for p in ('items', 'threads', 'report', 'leave', 'items/1/delete'):
            self.assertEqual(g.post(p, {})[0], 401, p)

    def test_item_and_search(self):
        u = self.user()
        i = u.item(title='특별한 50%_할인 의자', price='12,50')[1]['id']
        d = self.guest().get('items/%d' % i)[1]
        self.assertEqual((d['price'], d['mine'], 'email' in d['seller']), (1250, False, False))
        u.item(title='특별한 밥솥', price='90', cat='가전')
        u.item(title='특별한 책', price='', free=True, cat='책')
        f = lambda q: [x['title'] for x in self.guest().get('items?' + q)[1]['items']]
        from urllib.parse import quote
        self.assertEqual(len(f('q=' + quote('특별한'))), 3)
        self.assertEqual(f('q=' + quote('50%_')), ['특별한 50%_할인 의자'])
        self.assertEqual(f('q=' + quote('%_%')), [])
        self.assertEqual(f('q=' + quote('특별한 밥')), ['특별한 밥솥'])
        self.assertEqual(len(f('q=' + quote('특별한') + '&max=12,50')), 2)
        self.assertEqual(f('q=' + quote('특별한') + '&free=1'), ['특별한 책'])
        self.assertEqual(f('q=' + quote('특별한') + '&cat=' + quote('가전')), ['특별한 밥솥'])
        self.assertEqual(f('q=' + quote("' OR 1=1 --")), [])
        for bad in (dict(title=''), dict(price='-3'), dict(price='abc'), dict(price='0'), dict(price='1e5'), dict(cat='x'), dict(area='x'), dict(title='가' * 61), dict(photos=['0' * 32])):
            self.assertEqual(u.item(**bad)[0], 400, bad)

    def test_pages(self):
        u = self.user()
        for k in range(26):
            u.item(title='쪽나눔 %d' % k)
        from urllib.parse import quote
        a = u.get('items?q=' + quote('쪽나눔'))[1]
        b = u.get('items?q=%s&before=%d' % (quote('쪽나눔'), a['items'][-1]['id']))[1]
        self.assertEqual((len(a['items']), a['more'], len(b['items']), b['more']), (24, True, 2, False))

    def test_only_owner(self):
        a, b = self.user(), self.user()
        i = a.item()[1]['id']
        for p, d in [('', dict(title='바꿈', price='1', cat='책', area='파리 1구')), ('/status', {'status': 2}), ('/delete', {})]:
            self.assertEqual(b.post('items/%d%s' % (i, p), d)[0], 403, p)
        self.assertEqual(a.post('items/%d/status' % i, {'status': 2})[0], 200)
        m = a.get('mine')[1]
        self.assertEqual((m['sold'], m['sum']), (1, 4500))
        self.assertEqual(a.post('items/%d/delete' % i, {})[0], 200)
        self.assertEqual(a.get('items/%d' % i)[0], 404)

    def test_photos(self):
        a, b = self.user(), self.user()
        p = a.photo()[1]['id']
        r, raw = a.call('GET', '/photo/%s.jpg' % p)
        self.assertEqual(r.status, 200)
        self.assertNotIn(b'GPS', raw)
        self.assertNotIn(b'trailing', raw)
        self.assertIn(b'imagedata', raw)
        self.assertEqual(a.photo(b'<html>')[0], 400)
        self.assertEqual(a.photo(b'\xff\xd8\xff')[0], 400)
        self.assertEqual(b.item(photos=[p])[0], 400, '남의 사진은 쓸 수 없다')
        p2 = a.photo()[1]['id']
        i = a.item(photos=[p, p2])[1]['id']
        self.assertEqual(a.item(photos=[p])[0], 400, '다른 글의 사진은 다시 쓸 수 없다')
        a.post('items/%d' % i, dict(title='바꿈', price='5', cat='책', area='파리 1구', photos=[p2]))
        self.assertEqual(a.get('items/%d' % i)[1]['photos'], [p2])
        self.assertEqual(a.call('GET', '/photo/%s.jpg' % p)[0].status, 404)
        a.post('items/%d/delete' % i, {})
        self.assertFalse(os.path.exists(server.photo_path(p2)))

    def test_chat(self):
        a, b, x = self.user('판매'), self.user('구매'), self.user('남남')
        i = a.item()[1]['id']
        t = b.post('threads', {'item': i})[1]['id']
        self.assertEqual(b.post('threads', {'item': i})[1]['id'], t, '같은 물건은 대화도 하나')
        self.assertEqual(a.post('threads', {'item': i})[0], 400)
        self.assertEqual(a.get('threads')[1]['threads'], [], '빈 대화는 판매자에게 보이지 않는다')
        self.assertEqual(x.get('threads/%d' % t)[0], 404)
        self.assertEqual(x.post('threads/%d/messages' % t, {'text': '훔쳐보기'})[0], 404)
        self.assertEqual(x.post('threads/%d/meet' % t, {'do': 'no'})[0], 404)
        b.post('threads/%d/messages' % t, {'text': '<b>안녕</b>\n두 줄'})
        self.assertEqual(b.post('threads/%d/messages' % t, {'text': '  '})[0], 400)
        self.assertEqual(a.get('me')[1]['unread'], 1)
        m = a.get('threads/%d' % t)[1]['messages']
        self.assertEqual((m[0]['text'], m[0]['mine']), ('<b>안녕</b>\n두 줄', False))
        self.assertEqual(a.get('me')[1]['unread'], 0)
        self.assertEqual(a.get('threads/%d?after=%d' % (t, m[0]['id']))[1]['messages'], [])

    def test_meet(self):
        a, b = self.user(), self.user()
        t = b.post('threads', {'item': a.item()[1]['id']})[1]['id']
        at = time.strftime('%Y-%m-%dT%H:%M', time.localtime(time.time() + 90000))
        go = lambda u, **d: u.post('threads/%d/meet' % t, d)[0]
        self.assertEqual(go(b, do='ask', at='2020-01-01T10:00', place='역 앞'), 400)
        self.assertEqual(go(b, do='ask', at='x', place='역 앞'), 400)
        self.assertEqual(go(b, do='ask', at=at, place='역 앞'), 200)
        self.assertEqual(go(b, do='ok', at=at, place='역 앞'), 409, '제안한 사람이 스스로 확정할 수 없다')
        self.assertEqual(go(a, do='ok', at=at, place='다른 곳'), 409)
        self.assertEqual(go(a, do='ok', at=at, place='역 앞'), 200)
        self.assertTrue(b.get('threads/%d' % t)[1]['meet']['ok'])
        self.assertEqual(go(b, do='no'), 200)
        self.assertIsNone(a.get('threads/%d' % t)[1]['meet'])

    def test_block_and_report(self):
        a, b = self.user(), self.user()
        i = a.item(title='차단시험')[1]['id']
        t = b.post('threads', {'item': i})[1]['id']
        aid = a.get('me')[1]['me']['id']
        self.assertEqual(b.post('report', {'item': i, 'reason': '이상한 이유'})[0], 400)
        self.assertEqual(a.post('report', {'item': i, 'reason': server.REASONS[0]})[0], 400)
        self.assertEqual(b.post('report', {'item': i, 'reason': server.REASONS[0], 'text': '돈', 'block': True})[0], 200)
        self.assertEqual(b.get('items/%d' % i)[0], 404)
        self.assertNotIn(i, [x['id'] for x in b.get('items')[1]['items']])
        for u in (a, b):
            self.assertEqual(u.post('threads/%d/messages' % t, {'text': '안녕'})[0], 403)
        b.post('users/%d/block' % aid, {'on': False})
        self.assertEqual(b.get('items/%d' % i)[0], 200)

    def test_leave_and_export(self):
        a, b = self.user('떠남'), self.user()
        p = a.photo()[1]['id']
        i = a.item(photos=[p])[1]['id']
        t = b.post('threads', {'item': i})[1]['id']
        a.post('threads/%d/messages' % t, {'text': '안녕하세요'})
        r, raw = a.call('GET', '/api/export')
        self.assertIn('attachment', r.getheader('Content-Disposition'))
        self.assertEqual(json.loads(raw)['보낸 메시지'][0]['text'], '안녕하세요')
        old = a.sid
        self.assertEqual(a.post('leave', {})[0], 200)
        a.sid = old
        self.assertIsNone(a.get('me')[1]['me'])
        self.assertFalse(os.path.exists(server.photo_path(p)))
        d = b.get('threads/%d' % t)[1]
        self.assertEqual((d['other']['name'], d['item']['removed']), ('탈퇴한 회원', True))
        self.assertEqual(b.post('threads/%d/messages' % t, {'text': '안녕'})[0], 403)
        self.assertFalse(self.sql('SELECT 1 FROM users WHERE email=?', a.email))

    def admin(self):
        u = self.user('운영')
        self.sql('UPDATE users SET admin=1 WHERE email=?', u.email)
        return u

    def uid(self, u):
        return u.get('me')[1]['me']['id']

    def test_admin_only(self):
        u, i = self.user(), None
        i = u.item()[1]['id']
        for p in ('reports', 'reports/1', 'users', 'users/1', 'log'):
            self.assertEqual(u.get('admin/' + p)[0], 403, p)
            self.assertEqual(self.guest().get('admin/' + p)[0], 401, p)
        for p in ('reports/1/chat', 'reports/1/resolve', 'items/%d/hide' % i, 'users/1/ban'):
            self.assertEqual(u.post('admin/' + p, {'on': True, 'days': 7, 'reason': '이유입니다'})[0], 403, p)
        self.assertNotIn('todo', u.get('me')[1])

    def test_report_to_hide_and_appeal(self):
        m, a, b, x = self.admin(), self.user('판매'), self.user('신고'), self.user('또신고')
        p = a.photo()[1]['id']
        i = a.item(title='가짜 가방', photos=[p])[1]['id']
        t = b.post('threads', {'item': i})[1]['id']
        b.post('threads/%d/messages' % t, {'text': '진짜인가요'})
        for u in (b, x):
            u.post('report', {'item': i, 'reason': server.REASONS[1], 'text': '가짜'})
        a.post('items/%d' % i, dict(title='진짜 가방', price='45', cat='가구', area='파리 15구', photos=[p]))
        rs = [r for r in m.get('admin/reports')[1]['reports'] if r['title'] == '진짜 가방']
        r = m.get('admin/reports/%d' % rs[0]['id'])[1]
        self.assertEqual((r['snap']['title'], r['same'], r['talked']), ('가짜 가방', 1, True))
        self.assertEqual([y['text'] for y in m.post('admin/reports/%d/chat' % r['id'], {})[1]['messages']], ['진짜인가요'])
        self.assertEqual(m.get('admin/log')[1]['log'][0]['what'], '대화 열람')
        go = lambda **d: m.post('admin/reports/%d/resolve' % r['id'], d)[0]
        self.assertEqual(go(hide=True, reason=''), 400)
        self.assertEqual(go(days=3, reason='이유입니다'), 400)
        self.assertEqual(go(hide=True, same=True, reason='가짜 물건입니다'), 200)
        self.assertEqual(go(hide=True, reason='가짜 물건입니다'), 409)
        self.assertEqual(x.get('sent')[1]['reports'][0]['done'], True)
        self.assertEqual(x.get('items/%d' % i)[0], 404)
        self.assertNotIn(i, [y['id'] for y in x.get('items')[1]['items']])
        ph = '/photo/%s.jpg' % p
        self.assertEqual([u.call('GET', ph)[0].status for u in (x, self.guest(), a, m)], [404, 404, 200, 200])
        self.assertEqual(a.get('items/%d' % i)[1]['hidden'], '가짜 물건입니다')
        self.assertEqual(x.post('appeal', {'item': i, 'text': '억울합니다'})[0], 400)
        self.assertEqual(a.post('appeal', {'item': i, 'text': '영수증이 있습니다'})[0], 200)
        self.assertEqual(a.post('appeal', {'item': i, 'text': '영수증이 있습니다'})[0], 400)
        ap = [y for y in m.get('admin/reports')[1]['reports'] if y['appeal'] and y['title'] == '진짜 가방'][0]['id']
        self.assertEqual(m.post('admin/reports/%d/resolve' % ap, {'undo': True, 'reason': '영수증을 확인했습니다'})[0], 200)
        self.assertEqual(x.get('items/%d' % i)[0], 200)
        self.assertEqual(a.get('sent')[1]['reports'][0]['answer'], '영수증을 확인했습니다')

    def test_ban(self):
        m, a, b = self.admin(), self.user(), self.user()
        i = a.item()[1]['id']
        t = b.post('threads', {'item': i})[1]['id']
        uid = self.uid(a)
        self.assertEqual(m.post('admin/users/%d/ban' % self.uid(m), {'days': 7, 'reason': '이유입니다'})[0], 400)
        self.assertEqual(m.post('admin/users/%d/ban' % uid, {'days': -1, 'reason': '사기 신고가 확인됨'})[0], 200)
        self.assertEqual(a.get('me')[1]['me']['ban']['reason'], '사기 신고가 확인됨')
        self.assertEqual(a.item()[0], 403)
        self.assertEqual(a.post('threads/%d/messages' % t, {'text': '안녕'})[0], 403)
        self.assertEqual(b.post('threads/%d/messages' % t, {'text': '안녕'})[0], 403)
        self.assertEqual(b.get('items/%d' % i)[0], 404)
        self.assertEqual(a.post('leave', {})[0], 200)
        g = self.guest()
        code = g.post('code', {'email': a.email})[1]['dev_code']
        tok = g.post('login', {'email': a.email, 'code': code})[1]['token']
        self.assertEqual(g.post('join', dict(email=a.email, token=tok, name='다시', area='파리 1구', langs=['한국어'], adult=True, terms=True, privacy=True))[0], 403, '탈퇴했다 다시 가입해도 정지는 남는다')

    def test_ban_ends(self):
        m, a = self.admin(), self.user()
        m.post('admin/users/%d/ban' % self.uid(a), {'days': 7, 'reason': '이유입니다'})
        self.assertEqual(a.item()[0], 403)
        self.sql('UPDATE users SET banned=? WHERE email=?', int(time.time()) - 1, a.email)
        self.assertEqual(a.item()[0], 200)
        self.assertIsNone(a.get('me')[1]['me']['ban'])

    def test_old_data(self):
        """운영자 기능이 없던 때의 자료를 열어도 그대로 쓸 수 있다."""
        d, keep = tempfile.mkdtemp(prefix='market_old_'), server.DATA
        try:
            c = sqlite3.connect(os.path.join(d, 'market.db'))
            c.executescript(server.SCHEMA)
            c.execute("INSERT INTO users(email,name,area,langs,agreed,created) VALUES('o@example.com','옛회원','파리 1구','한국어',1,1)")
            c.commit()
            c.close()
            server.DATA = d
            server.setup()
            server.setup()
            c = server.connect()
            self.assertEqual(tuple(server.one(c, 'SELECT name, admin, banned FROM users')), ('옛회원', 0, 0))
            c.close()
        finally:
            server.DATA = keep
            shutil.rmtree(d, ignore_errors=True)

    def deal(self):
        a, b = self.user('판매'), self.user('구매')
        i = a.item(title='후기 물건')[1]['id']
        t = b.post('threads', {'item': i})[1]['id']
        return a, b, i, t

    def reviews(self, who, uid):
        return [r['text'] for r in who.get('users/%d' % uid)[1]['list']]

    def test_reviews(self):
        a, b, i, t = self.deal()
        x, aid, bid = self.user(), self.uid(a), self.uid(b)
        done = lambda **d: a.post('items/%d/status' % i, dict(d, status=2))[0]
        self.assertEqual(done(buyer=bid), 400, '말을 걸지 않은 사람은 고를 수 없다')
        b.post('threads/%d/messages' % t, {'text': '살게요'})
        self.assertEqual(done(buyer=self.uid(x)), 400)
        self.assertEqual(b.get('items/%d/partners' % i)[0], 403)
        self.assertEqual(b.post('items/%d/review' % i, {'score': 3})[0], 400, '거래 전에는 쓸 수 없다')
        self.assertEqual(done(buyer=bid), 200)
        self.assertTrue(b.get('threads/%d' % t)[1]['review'])
        self.assertEqual(b.get('threads/%d' % t)[1]['messages'][-1]['sys'], 1)
        self.assertEqual([r['id'] for r in b.get('mine')[1]['review']], [i])
        self.assertEqual(x.post('items/%d/review' % i, {'score': 1})[0], 400)
        for bad in ({'score': 4}, {'score': True}, {}, {'score': 3, 'text': '가' * 501}):
            self.assertEqual(b.post('items/%d/review' % i, bad)[0], 400, bad)
        self.assertEqual(b.post('items/%d/review' % i, {'score': 3, 'text': '친절해요'})[0], 200)
        self.assertEqual(b.post('items/%d/review' % i, {'score': 1})[0], 400, '한 번만 쓴다')
        self.assertEqual(self.reviews(a, aid), [], '상대가 쓰기 전에는 보이지 않는다')
        self.assertEqual(self.reviews(b, aid), ['친절해요'])
        self.assertEqual(a.post('items/%d/status' % i, {'status': 0})[0], 400)
        self.assertEqual(a.post('items/%d/review' % i, {'score': 2, 'text': '보통'})[0], 200)
        self.assertEqual((self.reviews(x, aid), self.reviews(x, bid)), (['친절해요'], ['보통']))
        self.assertEqual([x.get('users/%d' % aid)[1][k] for k in ('reviews', 'good')], [1, 1])
        a.post('items/%d/delete' % i, {})
        self.assertEqual(self.reviews(x, aid), ['친절해요'], '글을 지워도 후기는 남는다')

    def test_review_time(self):
        a, b, i, t = self.deal()
        b.post('threads/%d/messages' % t, {'text': '살게요'})
        a.post('items/%d/status' % i, {'status': 2, 'buyer': self.uid(b)})
        b.post('items/%d/review' % i, {'score': 1, 'text': '늦었어요'})
        self.sql('UPDATE items SET done_at=done_at-? WHERE id=?', server.REVIEW_TIME + 5, i)
        self.assertEqual(self.reviews(self.guest(), self.uid(a)), ['늦었어요'])
        self.assertEqual(a.post('items/%d/review' % i, {'score': 1})[0], 400, '기간이 지나면 쓸 수 없다')
        self.assertEqual(a.get('mine')[1]['review'], [])

    def test_review_report(self):
        a, b, i, t = self.deal()
        m, aid = self.admin(), self.uid(a)
        b.post('threads/%d/messages' % t, {'text': '살게요'})
        a.post('items/%d/status' % i, {'status': 2, 'buyer': self.uid(b)})
        for u, s in ((b, '나쁜 말'), (a, '좋아요')):
            u.post('items/%d/review' % i, {'score': 1, 'text': s})
        rev = a.get('users/%d' % aid)[1]['list'][0]['id']
        self.assertEqual(b.post('report', {'review': rev, 'reason': server.REASONS[3]})[0], 400)
        self.assertEqual(a.post('report', {'review': rev, 'reason': server.REASONS[3]})[0], 200)
        rid = [r for r in m.get('admin/reports')[1]['reports'] if r['review']][-1]['id']
        self.assertEqual(m.get('admin/reports/%d' % rid)[1]['snap']['descr'], '나쁜 말')
        self.assertEqual(m.post('admin/reports/%d/resolve' % rid, {'hide': True, 'reason': '욕설이 있습니다'})[0], 200)
        self.assertEqual(self.reviews(a, aid), [])
        self.assertEqual(a.get('users/%d' % aid)[1]['reviews'], 0)
        self.assertEqual(b.get('users/%d' % aid)[1]['list'][0]['hidden'], '욕설이 있습니다')
        self.assertEqual(b.post('appeal', {'review': rev, 'text': '욕설이 아닙니다'})[0], 200)
        ap = [r for r in m.get('admin/reports')[1]['reports'] if r['appeal'] and r['review']][-1]['id']
        self.assertEqual(m.post('admin/reports/%d/resolve' % ap, {'undo': True, 'reason': '다시 확인했습니다'})[0], 200)
        self.assertEqual(self.reviews(a, aid), ['나쁜 말'])

    def test_japanese(self):
        """회원이 보는 문장에 모두 일본어가 있는지 본다."""
        here = os.path.dirname(os.path.abspath(server.__file__))

        def read(f):
            with open(os.path.join(here, f), encoding='utf-8') as x:
                return x.read()
        ja = json.loads(read('static/ja.js').split('window.JA = ')[1].rstrip(';\n'))
        js = read('static/app.js')
        member = js[:js.index('// 운영자\n')] + js[js.index('const ROUTES = ['):]
        need = set(re.findall(r"\bT\('((?:[^'\\\\]|\\\\.)*)'", member)) | set(server.CATS + server.REASONS + server.SPECS + server.SECTORS + server.TALKS + server.TYPES + server.WAITS + server.GOOD + server.BAD + server.AGAIN + server.NEWP + server.DOC_REASONS) | {a for a in server.AREAS if not re.match(r'파리 \d+구$', a)}
        src = read('server.py')
        src_member = src[:src.index('# ---- 운영자 ----')] + src[src.index('# 정지된 회원도'):]
        need |= {m for m in re.findall(r"(?:Err\(\d+, |return )'([^'%]*[가-힣][^'%]*)'\)?\n", src_member)}
        need |= {m for m in re.findall(r"say\(.*?'([^']+)', 1\)", src)}
        self.assertGreater(len(need), 230)
        self.assertEqual(sorted(k for k in need if k not in ja), [])
        for k, v in ja.items():
            self.assertEqual(sorted(re.findall(r'\{\d\}', k)), sorted(re.findall(r'\{\d\}', v)), k)
            self.assertNotRegex(v, '[가-힣]', k)
        left = [l.strip()[:80] for l in member.split('\n') if not re.match(r'\s*(//|const RULES|\[/\^)', l) and re.search("'[^']*[가-힣]", re.sub(r"/\*.*?\*/|\bT\([^()]*?'(?:[^'])*'(?: : '[^']*')?|/\^파리.*?/", '', l)) and '한국어' not in l and '탈퇴한 회원' not in l]
        self.assertEqual(left, [], '번역을 거치지 않는 문장')

    URL = 'https://www.doctolib.fr/dermatologue/paris/exemple-%s-paris'

    def visit(self, **k):
        return dict(dict(kind='visit', fee='60', type='첫 진료', when=server.halves()[0], talks=['영어'], wait='2주 안', points=['설명을 자세히 해 줌', '30분 넘게 기다림'], again='네', text='입구는 안뜰 쪽', agree=True), **k)

    def doctor(self, u, slug, **k):
        return u.post('doctors', dict(dict(url=self.URL % slug, name='Exemple ' + slug, spec='피부과', area='파리 15구', sector='섹터 2', seen=True, **self.visit()), **k))

    def test_doctor_address(self):
        u = self.user()
        d = u.post('doctors/find', {'url': '진료 받은 분 Dr Exemple A HTTPS://www.doctolib.fr/Dermatologue/paris/exemple-a-paris/booking/motives?pid=practice-1&x=2 공유'})[1]
        self.assertEqual(d, {'id': None, 'url': self.URL % 'a', 'name': 'Exemple A', 'spec': '피부과'})
        for bad in ('', 'https://www.doctolib.fr/dermatologue/paris', 'https://evil.example/dermatologue/paris/x-y', 'https://www.doctolib.fr.evil.example/a1/b1/c1', 'javascript:alert(1)', 'https://www.doctolib.fr/search/x1/y1', 5):
            self.assertEqual(u.post('doctors/find', {'url': bad})[0], 400, bad)

    def test_doctor_reviews(self):
        a, b, w = self.user('비밀작성자'), self.user(), self.guest()
        self.assertEqual(self.doctor(w, 'r')[0], 401)
        self.assertEqual(self.doctor(a, 'r', seen=False)[0], 400)
        for bad in (dict(agree=False), dict(talks=[]), dict(talks=['라틴어']), dict(points=[1]), dict(points='x'), dict(when='2001-1'), dict(again=True), dict(type=[]), dict(fee='많이'), dict(text='가' * 201), dict(kind='other'), dict(spec='없는 과')):
            self.assertEqual(self.doctor(a, 'r', **bad)[0], 400, bad)
        self.assertEqual(self.sql("SELECT count(*) FROM doctors WHERE path LIKE '%exemple-r-%'"), [(0,)])
        did = self.doctor(a, 'r')[1]['id']
        self.assertEqual(self.doctor(b, 'r', fee='75,50', again='아니요')[1]['id'], did)
        d = w.get('doctors/%d' % did)[1]
        self.assertEqual((d['visits'], d['yes'], d['no'], d['fee'], d['paid'], d['talks']), (2, 1, 1, [6000, 7550], True, ['영어']))
        raw = json.dumps([d, w.get('doctors')[1]], ensure_ascii=False)
        for secret in ('비밀작성자', a.email, '"uid"', 'agreed', 'created'):
            self.assertNotIn(secret, raw)
        self.assertEqual([x['mine'] for x in a.get('doctors/%d' % did)[1]['list']], [True, False])
        self.assertEqual(a.post('doctors/%d/visit' % did, self.visit(again='잘 모르겠어요'))[0], 200)  # 다시 쓰면 고쳐집니다.
        d = w.get('doctors/%d' % did)[1]
        self.assertEqual((d['visits'], d['yes']), (2, 0))
        mine = [x['id'] for x in a.get('doctors/%d' % did)[1]['list'] if x['mine']][0]
        self.assertEqual(b.post('visits/%d/delete' % mine, {})[0], 404)
        self.assertIn('의사 후기', a.get('export')[1])
        self.assertEqual(len(a.get('export')[1]['의사 후기']), 1)
        a.post('leave', {})
        self.assertEqual(w.get('doctors/%d' % did)[1]['visits'], 1)
        last = b.get('doctors/%d' % did)[1]['list'][0]['id']
        self.assertEqual(b.post('visits/%d/delete' % last, {}), (200, {'left': False}))
        self.assertEqual(w.get('doctors/%d' % did)[0], 404)

    def test_doctor_order_and_filter(self):
        a, b = self.user(), self.user()
        good = self.doctor(a, 'good', spec='안과')[1]['id']
        poor = self.doctor(a, 'poor', spec='안과', again='아니요', talks=['한국어', '프랑스어'])[1]['id']
        page = self.doctor(b, 'page', spec='안과', kind='page', newp='받음', fee='')[1]['id']
        ids = lambda q: [d['id'] for d in a.get('doctors?' + q)[1]['doctors']]
        from urllib.parse import quote
        self.assertEqual(ids('spec=' + quote('안과')), [good, poor, page])
        self.assertEqual(ids('spec=' + quote('안과') + '&talk=' + quote('한국어')), [poor])
        self.assertEqual(ids('spec=' + quote('안과') + '&area=' + quote('불로뉴')), [])
        self.sql('UPDATE users SET banned=? WHERE email=?', server.FOREVER, b.email)
        self.assertEqual(ids('spec=' + quote('안과')), [good, poor])

    def test_doctor_operator(self):
        a, b, adm, w = self.user('숨은작성자'), self.user('숨은신고자'), self.user(), self.guest()
        self.sql('UPDATE users SET admin=1 WHERE email=?', adm.email)
        did = self.doctor(a, 'op')[1]['id']
        vid = w.get('doctors/%d' % did)[1]['list'][0]['id']
        self.assertEqual(a.post('doctors/%d/note' % did, {'visit': vid, 'reason': server.DOC_REASONS[3], 'text': ''})[0], 400)
        self.assertEqual(b.post('doctors/%d/note' % did, {'visit': vid, 'reason': '없는 이유', 'text': ''})[0], 400)
        self.assertEqual(b.post('doctors/%d/note' % did, {'visit': vid, 'reason': server.DOC_REASONS[2], 'text': '병명'})[0], 200)
        self.assertEqual(b.post('doctors/%d/note' % did, {'visit': vid, 'reason': server.DOC_REASONS[2], 'text': ''})[0], 400)
        self.assertEqual(b.get('admin/doctors')[0], 403)
        d = adm.get('admin/doctors')[1]
        for secret in ('숨은', a.email, b.email, 'uid'):
            self.assertNotIn(secret, json.dumps(d, ensure_ascii=False))
        nid = [n['id'] for n in d['notes'] if n['doctor'] == did][0]
        self.assertEqual(adm.post('admin/docnotes/%d' % nid, {'do': 'visit', 'reason': ''})[0], 400)
        self.assertEqual(adm.post('admin/docnotes/%d' % nid, {'do': 'visit', 'reason': '병명이 적혀 있습니다'})[0], 200)
        self.assertEqual(w.get('doctors/%d' % did)[0], 404)
        self.assertEqual(a.get('doctors/%d' % did)[1]['list'][0]['hidden'], '병명이 적혀 있습니다')
        self.assertEqual(a.post('doctors/%d/visit' % did, self.visit())[0], 400)
        self.assertEqual(a.post('doctors/%d/note' % did, {'visit': vid, 'text': '병명이 아닙니다'})[0], 200)
        nid = [n['id'] for n in adm.get('admin/doctors')[1]['notes'] if n['doctor'] == did][0]
        self.assertEqual(adm.post('admin/docnotes/%d' % nid, {'do': 'undo', 'reason': '확인했습니다'})[0], 200)
        self.assertEqual(w.get('doctors/%d' % did)[0], 200)
        b.post('doctors/%d/note' % did, {'reason': server.DOC_REASONS[4], 'text': ''})
        nid = [n['id'] for n in adm.get('admin/doctors')[1]['notes'] if n['doctor'] == did][0]
        self.assertEqual(adm.post('admin/docnotes/%d' % nid, {'do': 'doctor', 'reason': '본인 요청입니다'})[0], 200)
        self.assertEqual(w.get('doctors/%d' % did)[0], 404)
        self.assertEqual(self.doctor(b, 'op')[0], 400)
        self.assertEqual(adm.post('admin/doctors/%d/show' % did, {})[0], 200)
        self.assertEqual(w.get('doctors/%d' % did)[0], 200)
        for l in adm.get('admin/log')[1]['log']:
            self.assertNotIn('숨은', l['name'])

    def test_web_safety(self):
        u = self.user()
        self.assertEqual(u.post('logout', {}, {'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(u.post('logout', {}, {'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(u.call('GET', '/api/me', None, {'Host': 'evil.example'})[0].status, 403)
        for p in ('/server.py', '/data/market.db', '/../server.py', '/photo/../market.db', '/photo/%2e%2e.jpg'):
            self.assertEqual(u.call('GET', p)[0].status, 404, p)
        r, _ = u.call('GET', '/')
        self.assertIn("default-src 'self'", r.getheader('Content-Security-Policy'))
        self.assertEqual(u.call('POST', '/api/items', b'[1]')[0].status, 400)
        self.assertEqual(u.call('POST', '/api/items', b'{bad')[0].status, 400)
        self.assertEqual(u.post('items', {'title': 5})[0], 400)
        self.assertEqual(u.call('POST', '/api/items', b'x' * 70000)[0].status, 413)

    def test_at_the_same_time(self):
        u, out = self.user(), []
        ts = [threading.Thread(target=lambda k=k: out.append(u.item(title='동시 %d' % k)[0])) for k in range(20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(out, [200] * 20)


if __name__ == '__main__':
    unittest.main()
