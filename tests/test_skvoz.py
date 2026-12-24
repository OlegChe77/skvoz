"""Автотесты Skvoz (только стандартная библиотека, без интернета и прав администратора).
Запуск: python\\python.exe tests\\test_skvoz.py

Настоящий прокси, winws и папку data не трогают: файлы - во временной папке, реестр - в HKCU\\Software\\SkvozTest.
"""
import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import winreg
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))   # встроенный Python сам берёт модули из папки, где лежит python\

import engine      # noqa: E402
import idn         # noqa: E402
import probe       # noqa: E402
import skvoz       # noqa: E402
import updater     # noqa: E402
import vpn         # noqa: E402
import xray        # noqa: E402

VLESS = ('vless://11111111-1111-1111-1111-11111111111{n}@h{n}.example.com:443?security=tls&type=tcp'
         '#%F0%9F%87%A9%F0%9F%87%AA%20Germany')
RF = 'xn--e1afmkfd.xn--p1ai'   # пример.рф
KEY = r'Software\SkvozTest'


def server(n, cc='DE'):
    return {'id': f'x{n}', 'src': 'own', 'kind': 'x', 'proto': 'vless', 'net': 'raw', 'sec': 'tls', 'host': f'h{n}',
            'port': 443, 'cc': cc, 'country': vpn.country(cc), 'city': '', 'name': '', 'link': VLESS.format(n=n)}


class Base(unittest.TestCase):
    def setUp(self):
        self.assertEqual(Path(skvoz.__file__).resolve().parent, ROOT)   # проверяем именно эту копию
        self.tmp = Path(tempfile.mkdtemp(prefix='skvoz-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        for d in ('zapret', 'data', 'cache/vpn', 'lists'):
            (self.tmp / d).mkdir(parents=True)
        v = self.tmp / 'cache' / 'vpn'
        self.set(engine, ZDIR=str(self.tmp / 'zapret'), DATA=str(self.tmp / 'data'), CACHE=str(self.tmp / 'cache'),
                 kill_ours=lambda: None)
        self.set(xray, ROOT=self.tmp, XDIR=self.tmp / 'xray', EXE=self.tmp / 'xray' / 'xray.exe', VDIR=v,
                 BACKUP=v / 'proxy-backup.json', IS=KEY + r'\Internet Settings', RUNONCE=KEY + r'\RunOnce')
        self.set(vpn, CACHE=self.tmp / 'cache', DATA=self.tmp / 'data', VDIR=v, LIST_FILE=v / 'list.json',
                 RES_FILE=v / 'results.json', PREFS_FILE=self.tmp / 'data' / 'vpn.json',
                 SUBS_FILE=self.tmp / 'data' / 'vpn-subs.txt', _ras_up=lambda fresh=False: False)
        self.set(skvoz, DATA=self.tmp / 'data')
        for d, new in ((vpn._DATA, {'d': {'time': time.time(), 'items': [], 'sources': {}}}), (vpn.RES, {'r': {}}),
                       (vpn.SRC_ST, {}), (skvoz.SETTINGS, {**skvoz.DEFAULTS, 'test_sites': []}),
                       (vpn.STATE, {'phase': 'off', 'conn': None, 'xproc': None, 'proc': None, 'gen': 0, 'msg': '',
                                    'note': '', 'want': '', 'unseen': False, 'loading': False, 'error': None})):
            p = mock.patch.dict(d, new)
            p.start()
            self.addCleanup(p.stop)

    def set(self, mod, **kw):
        for k, v in kw.items():
            p = mock.patch.object(mod, k, v)
            p.start()
            self.addCleanup(p.stop)


# ---------------------------------------------------------------- 1. системный прокси

class Proxy(Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.drop)
        self.drop()
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, xray.IS).Close()

    @staticmethod
    def drop():
        for k in (KEY + r'\Internet Settings', KEY + r'\RunOnce', KEY):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
            except OSError:
                pass

    def command(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, xray.RUNONCE) as k:
                return winreg.QueryValueEx(k, xray.RUN_NAME)[0]
        except OSError:
            return None

    OLD = {'ProxyEnable': (1, winreg.REG_DWORD), 'ProxyServer': ('proxy "a"\\b:80', winreg.REG_SZ),
           'ProxyOverride': ('*.local;пример', winreg.REG_EXPAND_SZ), 'AutoConfigURL': None}

    def test_on_off(self):
        xray._reg_write(self.OLD)
        xray.proxy_on(10819)
        self.assertEqual(xray._reg_read()['ProxyServer'][0], '127.0.0.1:10819')
        self.assertTrue(self.command())
        self.assertLessEqual(len(self.command()), 260)
        self.assertTrue(xray.proxy_off())
        self.assertEqual(xray._reg_read(), self.OLD)
        self.assertIsNone(self.command())
        self.assertEqual(list(xray.VDIR.glob('proxy-*')), [])
        self.assertFalse(xray.proxy_off())

    def run_at_logon(self):
        r = subprocess.run(self.command(), capture_output=True, cwd=os.environ['SystemRoot'], timeout=20)
        self.assertEqual(r.returncode, 0, r)
        xray._runonce(None)   # Windows удаляет выполненную команду сама

    def test_logon_restores(self):
        xray._reg_write(self.OLD)
        xray.proxy_on(10819)
        self.run_at_logon()
        self.assertEqual(xray._reg_read(), self.OLD)
        # потом пользователь поставил другой прокси: запуск Skvoz не должен его затереть старой копией
        xray._reg_write({'ProxyServer': ('new:1', winreg.REG_SZ)})
        self.assertFalse(xray.proxy_off())
        self.assertEqual(xray._reg_read()['ProxyServer'][0], 'new:1')
        self.assertFalse(xray.BACKUP.exists())

    def test_logon_without_file(self):   # папку программы удалили
        xray.proxy_on(10819)
        xray._reg_file().unlink()
        self.run_at_logon()
        self.assertEqual(xray._reg_read()['ProxyEnable'][0], 0)

    def test_long_path(self):
        self.set(xray, BACKUP=Path('C:/' + 'x' * 200) / 'b.json')
        self.assertLessEqual(len(xray._runonce_cmd()), 260)
        self.assertIn('/d 0', xray._runonce_cmd())

    def test_cache_cleared(self):
        xray.proxy_on(10819)
        xray.BACKUP.unlink()
        self.assertTrue(xray.proxy_off())
        self.assertEqual(xray._reg_read()['ProxyEnable'][0], 0)
        self.assertIsNone(self.command())

    def test_backup_of_1_1(self):
        xray.BACKUP.write_text(json.dumps({'ProxyEnable': [0, 4], 'ProxyServer': None, 'ProxyOverride': None,
                                           'AutoConfigURL': ['http://pac', 1]}), encoding='utf-8')
        xray._reg_write({'ProxyEnable': (1, 4), 'ProxyServer': ('127.0.0.1:10819', 1)})
        self.assertTrue(xray.proxy_off())
        self.assertEqual(xray._reg_read()['AutoConfigURL'][0], 'http://pac')
        self.assertIsNone(xray._reg_read()['ProxyServer'])


# ---------------------------------------------------------------- 2. сторож VPN

class Proc:
    def __init__(self, dead=False):
        self.dead = dead

    def poll(self):
        return 1 if self.dead else None

    def kill(self):
        self.dead = True

    def wait(self, t=None):
        return 1


class Watchdog(Base):
    def setUp(self):
        super().setUp()
        self.servers = [server(1), server(2), server(3, 'NL'), server(4, 'RU')]
        vpn._DATA['d']['items'] = self.servers
        for s in self.servers:
            vpn.RES['r'][s['id']] = {'ok': True, 'ms': 100, 'cc': s['cc'], 't': time.time()}
        self.up, self.tried, self.proxy = {'x1', 'x2', 'x3', 'x4'}, [], mock.Mock(return_value=True)
        self.online = True
        self.answers = True

        def connect(s, gen=None):
            self.tried.append(s['id'])
            if s['id'] not in self.up:
                return 'сервер не отвечает'
            vpn.STATE['xproc'] = Proc()
            vpn.STATE['conn'].update(socks=1, http=2)
            return None

        def test(cc, ids):
            self.tested += 1
            vpn.TEST['running'] = False
        self.tested = 0
        self.set(vpn, _xray_connect=connect, _internet=lambda: self.online, _responds=lambda c: self.answers,
                 _test_safe=test, HEALTH_EVERY=0)
        self.set(xray, proxy_off=self.proxy)
        self.w = {}
        self.on(self.servers[0])

    def on(self, s, want='DE'):
        vpn.STATE.update(phase='on', gen=1, xproc=Proc(), want=want,
                         conn={**vpn._conn_info(s, 'xray'), 'socks': 1, 'http': 2})

    def test_core_died(self):
        vpn.STATE['xproc'].dead = True
        vpn.watch_once(self.w)
        st = vpn.status()
        self.assertEqual((st['phase'], st['conn']['id'], self.tested), ('on', 'x2', 0))
        self.assertIn('Ядро Xray остановилось', st['note'])
        self.assertTrue(self.proxy.called)

    def test_server_silent(self):
        self.answers = False
        vpn.watch_once(self.w)
        self.assertEqual(vpn.STATE['conn']['id'], 'x1')   # одна неудача - ещё не повод
        vpn.watch_once(self.w)
        self.assertEqual(vpn.STATE['conn']['id'], 'x2')

    def test_other_country(self):
        self.up = {'x3', 'x4'}
        vpn.STATE['xproc'].dead = True
        vpn.watch_once(self.w)
        self.assertEqual((vpn.STATE['conn']['id'], self.tried), ('x3', ['x2', 'x3']))

    def test_no_internet(self):
        self.answers = self.online = False
        for _ in range(5):
            self.w['next'] = 0
            vpn.watch_once(self.w)
        self.assertEqual((vpn.STATE['phase'], vpn.STATE['conn']['id'], self.tried), ('on', 'x1', []))

    def test_nothing_works(self):
        self.up = set()
        vpn.STATE['xproc'].dead = True
        vpn.watch_once(self.w)
        self.assertEqual((vpn.STATE['phase'], vpn.STATE['conn'], self.tested), ('off', None, 1))
        self.assertTrue(vpn.STATE['unseen'])
        self.assertIn('VPN отключён', vpn.status()['msg'])
        self.assertFalse(vpn.STATE['unseen'])
        self.assertTrue(self.proxy.called)
        self.assertNotIn('x4', self.tried)

    def test_user_disconnects_meanwhile(self):
        def test(cc, ids):
            vpn.TEST['running'] = False
            vpn.disconnect()
        self.up = set()
        self.set(vpn, _test_safe=test)
        vpn.STATE['xproc'].dead = True
        vpn.watch_once(self.w)
        self.assertEqual((vpn.STATE['phase'], vpn.STATE['msg'], vpn.STATE['unseen']), ('off', '', False))

    def wait_on(self):
        for _ in range(100):
            if vpn.STATE['phase'] != 'connecting':
                return
            time.sleep(0.02)

    def test_resume_after_update(self):
        vpn.save_resume()
        vpn.STATE.update(phase='off', conn=None, want='')
        vpn.resume(True)
        self.wait_on()
        self.assertEqual((vpn.STATE['phase'], vpn.STATE['conn']['id'], vpn.STATE['want']), ('on', 'x1', 'DE'))
        self.assertFalse((vpn.VDIR / 'resume.json').exists())

    def test_resume_server_gone(self):
        vpn.save_resume()
        vpn.STATE.update(phase='off', conn=None)
        self.up = {'x2'}
        vpn.resume(True)
        self.wait_on()
        self.assertEqual((vpn.STATE['phase'], vpn.STATE['conn']['id']), ('on', 'x2'))

    def test_no_resume(self):
        vpn.save_resume()
        vpn.STATE.update(phase='off', conn=None)
        vpn.resume(False)   # обычный запуск, а не обновление
        vpn.resume(True)    # VPN до обновления был выключен
        self.assertEqual(vpn.STATE['phase'], 'off')


# ---------------------------------------------------------------- 3. подписки

class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        body = VLESS.format(n=1).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body) + (50 if self.path == '/cut' else 0)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Subscriptions(Base):
    def setUp(self):
        super().setUp()
        srv = HTTPServer(('127.0.0.1', 0), Site)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f'http://127.0.0.1:{srv.server_address[1]}'
        self.set(vpn, GATE_URLS=[self.url + '/ gate'])

    def refresh(self, subs, on=('own',)):
        vpn.SUBS_FILE.write_text(subs, encoding='utf-8')
        vpn.PREFS_FILE.write_text(json.dumps({'on': {s['id']: s['id'] in on for s in vpn.SOURCES}}), encoding='utf-8')
        vpn._refresh()
        return vpn._DATA['d']['items']

    def test_bad_lines(self):
        bad = [self.url + '/my sub', 'http://[::1/x', self.url + '/подписка', 'http://a:port/', self.url + '/cut',
               'vmess://' + 'e30=', 'https://']
        items = self.refresh('\n'.join(bad + [self.url + '/ok', VLESS.format(n=2)]), ('own', 'gate'))
        self.assertEqual({x['host'] for x in items}, {'h1.example.com', 'h2.example.com'})
        self.assertIn('пробел', vpn.SRC_ST['own']['error'])
        self.assertTrue(vpn.SRC_ST['gate']['error'])
        self.assertIsNone(vpn.STATE['error'])

    def test_source_crash(self):
        """Непредвиденная ошибка одного источника: его прошлые серверы остаются, остальные обновляются."""
        vpn._DATA['d']['items'] = [{**server(7), 'src': 'ig-mix'}]

        def github(src):
            raise http.client.InvalidURL('x') if src['id'] == 'ig-mix' else KeyError('boom')
        self.set(vpn, _github=github)
        items = self.refresh(VLESS.format(n=2), ('own', 'ig-mix', 'ig-vless'))
        self.assertEqual(sorted(x['host'] for x in items), ['h2.example.com', 'h7'])
        self.assertTrue(vpn.SRC_ST['ig-vless']['error'])

    def test_bad_link(self):
        import base64
        vm = {'add': 'v.example.com', 'port': 443, 'id': 'abc', 'aid': 'мусор', 'net': 'ws', 'tls': 'tls'}
        bad = 'vmess://' + base64.b64encode(json.dumps(vm).encode()).decode()
        self.assertEqual([x['host'] for x in self.refresh(bad + '\n' + VLESS.format(n=3))], ['h3.example.com'])

    def test_gate_bad_row(self):
        import base64
        conf = base64.b64encode(b'remote 1.2.3.4 443\nproto tcp\n').decode()
        rows = [['a', '1.2.3.4', score, '1', '5', 'Japan', 'JP', '1', '', '', '', '', 'op', '', conf]
                for score in ('?', '10')]
        self.assertEqual(len(vpn._parse_gate('\n'.join(','.join(r) for r in rows))), 1)

    def test_proxy_not_cached(self):
        """После отключения VPN списки не должны качаться через его мёртвый порт."""
        with mock.patch('urllib.request.getproxies', return_value={'http': 'http://127.0.0.1:9'}), \
                mock.patch('urllib.request.proxy_bypass', return_value=False):
            with self.assertRaises(OSError):
                vpn._fetch(self.url + '/ok', timeout=5)
        self.assertIn('vless://', vpn._fetch(self.url + '/ok', timeout=5))


# ---------------------------------------------------------------- 4. кириллические домены

class Idn(Base):
    def test_convert(self):
        self.assertEqual(idn.to_ascii(' Пример.РФ. '), RF)
        self.assertEqual(idn.to_ascii('ya.ru'), 'ya.ru')
        for bad in ('', 'a..b', 'https://пример.рф', 'а' * 80 + '.рф', '# пример.рф'):
            self.assertEqual(idn.to_ascii(bad), '')
        self.assertEqual(idn.to_unicode(f'# x\nya.ru\nsub.{RF}\nxn--\nxn--zzzzzz99999.com'),
                         '# x\nya.ru\nsub.пример.рф\nxn--\nxn--zzzzzz99999.com')

    def test_clean_domains(self):
        self.assertEqual(skvoz.clean_domains(f'https://www.Пример.рф/путь, {RF} ya.ru:443 a_b.com мусор *.x.ru'),
                         [RF, 'ya.ru', 'a_b.com'])

    def test_lists(self):
        skvoz.write_list('my', 'пример.рф\nya.ru')
        f = self.tmp / 'data' / 'my-list.txt'
        self.assertEqual(f.read_text(encoding='utf-8'), f'{RF}\nya.ru\n')
        self.assertEqual(skvoz.read_list('my'), 'пример.рф\nya.ru\n')

    def test_saved_lists(self):
        my, exc = self.tmp / 'data' / 'my-list.txt', self.tmp / 'data' / 'exclude.txt'
        my.write_bytes('\ufeff# мои сайты\r\nПример.рф\r\nya.ru\r\n'.encode('utf-8'))
        exc.write_bytes('пример.рф\n'.encode('cp1251'))
        engine.ensure_lists()
        self.assertEqual(my.read_text(encoding='utf-8'), f'# мои сайты\n{RF}\nya.ru\n')
        self.assertEqual(exc.read_text(encoding='utf-8'), RF + '\n')
        before = my.stat().st_mtime_ns
        engine.ensure_lists()
        self.assertEqual(my.stat().st_mtime_ns, before)

    def test_vpn_direct(self):
        (self.tmp / 'data' / 'exclude.txt').write_text('пример.com\n# x.com\nya.com\n', encoding='utf-8')
        self.assertEqual(xray.direct_domains()[3:], ['domain:xn--e1afmkfd.com', 'domain:ya.com'])

    def test_settings(self):
        (self.tmp / 'data' / 'settings.json').write_text(json.dumps({'test_sites': ['пример.рф', 'ya.ru']}),
                                                         encoding='utf-8')
        self.assertEqual(skvoz.load_settings()['test_sites'], [RF, 'ya.ru'])
        t = probe.targets_for([RF])[0]
        self.assertEqual((t['name'], probe.host_of(t)), ('пример.рф', RF))


# ---------------------------------------------------------------- 5. проверка сайтов

class PlainTls:
    """Вместо TLS - открытое соединение с местным сервером."""
    def wrap_socket(self, sock, server_hostname=None):
        return sock


def answer(code):
    """Сервер, отвечающий на один запрос. -> функция connect для probe.check."""
    def connect(host):
        a, b = socket.socketpair()

        def serve():
            with b:
                b.recv(65536)
                if code:
                    b.sendall(f'HTTP/1.1 {code} X\r\nHost: {host}\r\n\r\nтело'.encode())
        threading.Thread(target=serve, daemon=True).start()
        return a
    return connect


class Probe(Base):
    T = {'id': 't', 'name': 't', 'url': 'https://t.example/', 'min': 5000}

    def setUp(self):
        super().setUp()
        self.set(probe.ssl, create_default_context=lambda *a, **k: PlainTls())

    def test_codes(self):
        for code, ok, refused in ((200, True, False), (404, True, False), (403, True, True), (451, True, True),
                                  (None, False, False)):
            r = probe.check(self.T, connect=answer(code))
            self.assertEqual((r['ok'], r['refused'], r['status']), (ok, refused, code), code)
        self.assertEqual(probe.check(self.T, connect=answer(403))['text'], 'сайт отвечает, но отказывает в доступе')
        self.assertIn('VPN', probe.check(self.T, connect=answer(None), vpn=True)['text'])

    def test_score(self):
        cells = {'a': probe.check(self.T, connect=answer(403)), 'b': probe.check(self.T, connect=answer(None))}
        self.assertEqual(skvoz.Picker._score(cells)[0], 1)

    def calls(self, **patches):
        calls = []

        def check_all(targets, dns=None, workers=12, connect=None, vpn=False):
            calls.append((connect, vpn))
            return {t['id']: {'ok': True, 'ms': 1} for t in targets}
        self.set(probe, check_all=check_all, resolve_all=lambda hosts: {
            h: {'sys': [], 'doh': None, 'ip': '1.1.1.1', 'differs': False, 'poisoned': False} for h in hosts})
        return calls

    def vpn_on(self, method='xray'):
        vpn.STATE.update(phase='on', gen=5, conn={'method': method, 'socks': 10818, 'country': 'Германия'})

    def test_check_now(self):
        calls = self.calls()
        self.assertIsNone(skvoz.check_now()['vpn'])
        self.assertEqual(calls.pop(), (None, False))
        self.vpn_on()
        with mock.patch.object(xray, 'socks_connect') as sc:
            r = skvoz.check_now()
            calls[0][0]('t.example')
            sc.assert_called_once_with(10818, 't.example')
        self.assertEqual((calls[0][1], r['vpn']), (True, {'country': 'Германия'}))

    def test_vpn_lost_while_checking(self):
        self.calls()
        self.vpn_on()
        orig = probe.check_all
        self.set(probe, check_all=lambda *a, **k: (vpn.STATE.update(phase='off'), orig(*a, **k))[1])
        self.assertIn('error', skvoz.check_now())

    def test_picker_direct(self):
        calls = self.calls()
        self.vpn_on()
        self.set(engine, start=lambda a: None, stop=lambda: None, installed=lambda: {'missing': [], 'broken': False})
        self.set(skvoz.time, sleep=lambda s: None)
        p = skvoz.Picker()
        self.set(skvoz, PICKER=p)
        p.st = {'running': True, 'results': [], 'apply': False}
        p._run(None)
        self.assertGreater(len(calls), 5)
        self.assertEqual(set(calls), {(None, False)})
        self.assertNotIn('error', p.st)

    def test_picker_tunnel(self):
        self.vpn_on('l2tp')
        self.assertIn('Отключите VPN', skvoz.Picker().start())

    def test_socks(self):
        srv = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(srv.close)
        got = []

        def serve():
            for code in (0, 5):
                c, _ = srv.accept()
                with c:
                    c.recv(3)
                    c.sendall(b'\x05\x00')
                    got.append(c.recv(100))
                    c.sendall(bytes([5, code, 0, 1]) + b'\0' * 6 + b'hello')
                    time.sleep(0.2)
        threading.Thread(target=serve, daemon=True).start()
        port = srv.getsockname()[1]
        with xray.socks_connect(port, 'a.example', timeout=5) as s:
            self.assertEqual(s.recv(5), b'hello')
        self.assertEqual(got[0], b'\x05\x01\x00\x03\x09a.example\x01\xbb')
        with self.assertRaises(OSError):
            xray.socks_connect(port, 'a.example', timeout=5)


# ---------------------------------------------------------------- 6. мелочи

class Misc(Base):
    def test_log_size(self):
        f = self.tmp / 'x.log'
        log = skvoz.LogFile(f, limit=10_000, keep=3_000)
        for i in range(2000):
            print(f'строка {i}', file=log, flush=True)
        log.f.close()
        lines = f.read_text(encoding='utf-8').splitlines()
        self.assertLessEqual(f.stat().st_size, 10_000)
        self.assertEqual(lines[-1], 'строка 1999')
        self.assertTrue(re.fullmatch(r'строка \d+', lines[0]), lines[0])
        n = f.stat().st_size
        log = skvoz.LogFile(f)   # следующий запуск дописывает
        print('ещё', file=log)
        log.f.close()
        self.assertGreater(f.stat().st_size, n)

    def test_updater_errors(self):
        errors = [urllib.error.HTTPError('u', c, 'Not Found', {}, None) for c in (403, 404, 500)] + [
            urllib.error.URLError(OSError(11001, 'getaddrinfo failed')), TimeoutError('timed out'),
            PermissionError(13, 'Permission denied', 'C:\\x\\skvoz.py'), OSError(28, 'No space left'),
            zipfile.BadZipFile('File is not a zip file'), json.JSONDecodeError('Expecting value', '', 0),
            http.client.IncompleteRead(b''), KeyError('x'), updater.UserError('в архиве нет файла VERSION')]
        for e in errors:
            text = re.sub(r'GitHub|VPN|VERSION|KeyError|cache\\skvoz\.log|skvoz\.py', '', updater._ru(e))
            self.assertRegex(text, '[а-я]')
            self.assertNotRegex(text, '[A-Za-z]', repr(e))
        with mock.patch.object(updater, '_get', side_effect=urllib.error.URLError('no net')), \
                mock.patch.dict(updater._state, {}):
            self.assertEqual(updater.apply()[1], 'Не удалось проверить обновление: нет связи с GitHub, '
                                                 'проверьте интернет или включите VPN')

    def test_release_has_all_modules(self):
        """Новый модуль легко забыть в сборке: программа из архива тогда не запустится."""
        src = (ROOT / 'tools' / 'build_zip.py').read_text(encoding='utf-8')
        for f in ROOT.glob('*.py'):
            self.assertIn(f"'{f.name}'", src)


if __name__ == '__main__':
    unittest.main()
