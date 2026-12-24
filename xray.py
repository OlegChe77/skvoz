"""Ядро Xray (github.com/XTLS/Xray-core): установка, разбор ссылок vless/vmess/trojan/ss, запуск, проверка
сервера через локальный SOCKS5 и системный прокси Windows.

Ссылки берутся из чужих списков, а ядро работает с правами администратора, поэтому конфигурация
собирается только из известных полей (значения - строки и числа в JSON), никаких путей к файлам и команд.
"""
import base64
import hashlib
import http.client
import io
import json
import os
import re
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import winreg
import zipfile
import ctypes
from pathlib import Path

import engine
import idn

ROOT = Path(__file__).resolve().parent
XDIR = ROOT / 'xray'
EXE = XDIR / 'xray.exe'
VDIR = ROOT / 'cache' / 'vpn'
REPO = 'XTLS/Xray-core'
ASSET = 'Xray-windows-64.zip'
NOWIN = 0x08000000
FP = {'chrome', 'firefox', 'safari', 'ios', 'android', 'edge', '360', 'qq', 'random', 'randomized',
      'randomizednoalpn', 'unsafe'}
NETS = {'tcp': 'raw', 'raw': 'raw', 'ws': 'ws', 'grpc': 'grpc', 'xhttp': 'xhttp', 'splithttp': 'xhttp',
        'httpupgrade': 'httpupgrade', 'kcp': 'kcp', 'mkcp': 'kcp'}
SS_METHODS = {'aes-128-gcm', 'aes-256-gcm', 'chacha20-poly1305', 'chacha20-ietf-poly1305', 'xchacha20-poly1305',
              'xchacha20-ietf-poly1305', '2022-blake3-aes-128-gcm', '2022-blake3-aes-256-gcm',
              '2022-blake3-chacha20-poly1305', 'none', 'plain'}


def log(*a):
    print(time.strftime('%H:%M:%S'), '[xray]', *a, flush=True)


# ---------------------------------------------------------------- установка

def version():
    try:
        return (XDIR / 'version.txt').read_text(encoding='utf-8').strip() if EXE.is_file() else None
    except OSError:
        return None


def install():
    """Последний Xray-core с GitHub: SHA-256 из API и из .dgst должны совпасть. -> версия."""
    with engine._get(f'https://api.github.com/repos/{REPO}/releases/latest') as r:
        rel = json.loads(r.read(2_000_000).decode('utf-8'))
    tag = str(rel.get('tag_name') or '')
    if not re.fullmatch(r'v\d+(\.\d+)*', tag):
        raise ValueError('непонятная версия Xray: ' + tag[:30])
    digest = ''
    for a in rel.get('assets') or []:
        if a.get('name') == ASSET and str(a.get('digest') or '').startswith('sha256:'):
            digest = a['digest'][7:].lower()
    base = f'https://github.com/{REPO}/releases/download/{tag}/'
    dgst = engine._read(base + ASSET + '.dgst', 100_000, 30).decode('utf-8', 'replace')
    m = re.search(r'SHA2?-?256\s*=\s*([0-9a-fA-F]{64})', dgst)
    want = {x for x in (digest, m.group(1).lower() if m else '') if x}
    if not want:
        raise ValueError('не нашёл контрольную сумму архива Xray')
    data = engine._read(base + ASSET, 80 * 1024 * 1024, 180)
    if any(hashlib.sha256(data).hexdigest() != w for w in want):
        raise ValueError('архив Xray не совпал с контрольной суммой - не ставлю')
    zf = zipfile.ZipFile(io.BytesIO(data))
    XDIR.mkdir(exist_ok=True)
    stop_all()
    for name in ('xray.exe', 'geoip.dat', 'geosite.dat', 'LICENSE'):
        try:
            body = zf.read(name)
        except KeyError:
            if name == 'xray.exe':
                raise ValueError('в архиве нет xray.exe')
            continue
        tmp = XDIR / (name + '.new')
        tmp.write_bytes(body)
        os.replace(tmp, XDIR / name)
    (XDIR / 'version.txt').write_text(tag, encoding='utf-8')
    time.sleep(1.0)
    if not EXE.is_file():
        raise ValueError('xray.exe пропал сразу после установки - скорее всего, его удалил антивирус. '
                         'Добавьте папку xray программы в исключения.')
    log('installed', tag)
    return tag


def stop_all():
    """Гасит xray.exe из нашей папки (не трогая чужие, например от v2rayN)."""
    target = os.path.normcase(str(EXE))
    for pid, p in engine.processes():
        if os.path.normcase(p) == target:
            engine._kill(pid)


# ---------------------------------------------------------------- ссылки

def _b64(s):
    s = s.strip().replace('-', '+').replace('_', '/')
    return base64.b64decode(s + '=' * (-len(s) % 4))


def _host_ok(h):
    return bool(h) and len(h) < 254 and re.fullmatch(r'[A-Za-z0-9.\-:\[\]]+', h) is not None


def parse(link):
    """Ссылка -> {proto, host, port, name, out (outbound без tag), net, sec} или None."""
    link = link.strip()
    try:
        scheme = link.split('://', 1)[0].lower()
        if scheme == 'vmess':
            return _vmess(link)
        if scheme not in ('vless', 'trojan', 'ss'):
            return None
        u = urllib.parse.urlsplit(link)
        name = urllib.parse.unquote(u.fragment)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        if scheme == 'ss':
            return _ss(u, name, q)
        host, port = u.hostname, u.port
        user = urllib.parse.unquote(u.username or '')
    except (ValueError, UnicodeDecodeError):
        return None
    if not _host_ok(host) or not port or not user:
        return None
    sec = q.get('security', 'tls' if scheme == 'trojan' else 'none') or 'none'
    stream = _stream(q, q.get('type', 'tcp'), sec, host)
    if stream is None:
        return None
    if scheme == 'vless':
        if not re.fullmatch(r'[\w-]{1,64}', user):
            return None
        if sec == 'none' and (q.get('encryption') or 'none') == 'none':
            return None   # открытый трафик: Xray 26 такой VLESS не запускает
        flow = q.get('flow', '')
        out = {'protocol': 'vless', 'settings': {'vnext': [{'address': host, 'port': port, 'users': [
            {'id': user, 'encryption': q.get('encryption') or 'none', **({'flow': flow} if flow else {})}]}]}}
    else:
        out = {'protocol': 'trojan', 'settings': {'servers': [{'address': host, 'port': port, 'password': user}]}}
    out['streamSettings'] = stream
    return {'proto': scheme, 'host': host, 'port': port, 'name': name, 'out': out,
            'net': stream['network'], 'sec': sec}


def _stream(q, net, sec, host):
    net = NETS.get((net or 'tcp').lower())
    if not net:
        return None
    st = {'network': net}
    h, path = q.get('host', ''), q.get('path', '') or '/'
    if net == 'ws':
        st['wsSettings'] = {'path': path, **({'host': h} if h else {})}
    elif net == 'httpupgrade':
        st['httpupgradeSettings'] = {'path': path, **({'host': h} if h else {})}
    elif net == 'grpc':
        st['grpcSettings'] = {'serviceName': q.get('serviceName', ''), 'multiMode': q.get('mode') == 'multi'}
    elif net == 'xhttp':
        x = {'path': path, 'mode': q.get('mode') or 'auto', **({'host': h} if h else {})}
        if q.get('extra'):
            try:
                extra = json.loads(q['extra'])
                if isinstance(extra, dict):
                    x['extra'] = extra
            except ValueError:
                pass
        st['xhttpSettings'] = x
    elif net == 'kcp':
        st['kcpSettings'] = {'header': {'type': q.get('headerType') or 'none'}, **({'seed': q['seed']} if q.get('seed') else {})}
    elif q.get('headerType') == 'http':
        st['rawSettings'] = {'header': {'type': 'http', 'request': {
            'path': [path], 'headers': {'Host': [x for x in h.split(',') if x] or [host]}}}}
    fp = q.get('fp', '').lower()
    fp = fp if fp in FP else 'chrome'
    sni = q.get('sni') or q.get('peer') or ''
    if sec == 'tls':
        t = {'serverName': sni or h or host, 'fingerprint': fp}
        if q.get('alpn'):
            t['alpn'] = [x for x in q['alpn'].split(',') if x]
        if re.fullmatch(r'[0-9a-fA-F:,~]{32,400}', q.get('pcs', '')):   # allowInsecure в Xray 26 убран
            t['pinnedPeerCertSha256'] = q['pcs']
        st['security'], st['tlsSettings'] = 'tls', t
    elif sec == 'reality':
        if not q.get('pbk'):
            return None
        r = {'serverName': sni, 'fingerprint': fp, 'publicKey': q['pbk'], 'shortId': q.get('sid', ''),
             'spiderX': q.get('spx', '')}
        if q.get('pqv'):
            r['mldsa65Verify'] = q['pqv']
        st['security'], st['realitySettings'] = 'reality', r
    elif sec not in ('none', ''):
        return None
    if q.get('fm'):   # finalmask: фрагментация и т.п. (новые версии Xray)
        try:
            fm = json.loads(q['fm'])
            if isinstance(fm, dict):
                st['finalmask'] = fm
        except ValueError:
            pass
    return st


def _vmess_json(link):
    """vmess://base64(JSON) - бывает с хвостом ?fp=...&sni=... после base64: его поля дополняют JSON."""
    body, _, qs = link[8:].split('#')[0].partition('?')
    d = json.loads(_b64(body).decode('utf-8'))
    if not isinstance(d, dict):
        raise ValueError('vmess: не JSON-объект')
    for k, v in urllib.parse.parse_qsl(qs):
        if k in ('fp', 'sni', 'alpn', 'host', 'path') and not d.get(k):
            d[k] = v
    return d


def _vmess(link):
    try:
        d = _vmess_json(link)
        host, port, uid = str(d.get('add', '')), int(d.get('port') or 0), str(d.get('id', ''))
    except (ValueError, TypeError, UnicodeDecodeError):
        return None
    if not _host_ok(host) or not port or not re.fullmatch(r'[\w-]{1,64}', uid):
        return None
    q = {'host': str(d.get('host') or ''), 'path': str(d.get('path') or ''), 'sni': str(d.get('sni') or ''),
         'alpn': str(d.get('alpn') or ''), 'fp': str(d.get('fp') or ''), 'headerType': str(d.get('type') or ''),
         'serviceName': str(d.get('path') or '') if d.get('net') == 'grpc' else ''}
    sec = 'tls' if d.get('tls') in ('tls', True) else 'none'
    stream = _stream(q, str(d.get('net') or 'tcp'), sec, host)
    if stream is None:
        return None
    out = {'protocol': 'vmess', 'settings': {'vnext': [{'address': host, 'port': port, 'users': [
        {'id': uid, 'alterId': int(d.get('aid') or 0), 'security': str(d.get('scy') or 'auto')}]}]},
        'streamSettings': stream}
    return {'proto': 'vmess', 'host': host, 'port': port, 'name': str(d.get('ps') or ''), 'out': out,
            'net': stream['network'], 'sec': sec}


def _ss(u, name, q):
    if q.get('plugin'):
        return None
    try:
        if u.username and not u.password and u.hostname:   # ss://base64(method:pass)@host:port
            method, pwd = _b64(urllib.parse.unquote(u.username)).decode('utf-8').split(':', 1)
            host, port = u.hostname, u.port
        elif u.password is not None:                        # ss://method:pass@host:port (SIP002 без base64)
            method, pwd = urllib.parse.unquote(u.username), urllib.parse.unquote(u.password)
            host, port = u.hostname, u.port
        else:                                               # ss://base64(method:pass@host:port)
            raw = _b64(u.netloc).decode('utf-8')
            cred, hp = raw.rsplit('@', 1)
            method, pwd = cred.split(':', 1)
            host, port = hp.rsplit(':', 1)
            port = int(port)
    except (ValueError, UnicodeDecodeError, TypeError):
        return None
    method = method.lower()
    if method not in SS_METHODS or not _host_ok(host) or not port:
        return None
    out = {'protocol': 'shadowsocks', 'settings': {'servers': [
        {'address': host, 'port': int(port), 'method': method, 'password': pwd}]},
        'streamSettings': {'network': 'raw'}}
    return {'proto': 'ss', 'host': host, 'port': int(port), 'name': name, 'out': out, 'net': 'raw', 'sec': method}


def share_link(link, title):
    """Та же ссылка с понятным названием (для телефона)."""
    if link.startswith('vmess://'):
        try:
            d = _vmess_json(link)
            d['ps'] = title
            return 'vmess://' + base64.b64encode(json.dumps(d, ensure_ascii=False).encode('utf-8')).decode()
        except (ValueError, UnicodeDecodeError):
            return link
    return link.split('#', 1)[0] + '#' + urllib.parse.quote(title)


# ---------------------------------------------------------------- конфигурация и запуск

def free_port(start=None):
    for p in ([start + i for i in range(30)] if start else []) + [0]:
        with socket.socket() as s:
            try:
                s.bind(('127.0.0.1', p))
                return s.getsockname()[1]
            except OSError:
                continue
    raise OSError('нет свободного порта')


def direct_domains():
    """Российские сайты - напрямую (многие не пускают зарубежные адреса)."""
    out = ['domain:ru', 'domain:su', 'domain:xn--p1ai']
    for f in (ROOT / 'lists' / 'exclude.txt', ROOT / 'data' / 'exclude.txt'):
        try:
            for line in f.read_text(encoding='utf-8-sig', errors='replace').splitlines():
                d = idn.to_ascii(line)   # «пример.com» кириллицей - в punycode, как в SNI
                if d and '_' not in d:
                    out.append('domain:' + d)
        except OSError:
            pass
    return out


def client_config(out, socks, http, logfile):
    o = json.loads(json.dumps(out))
    o['tag'] = 'proxy'
    has_geo = (XDIR / 'geoip.dat').is_file()
    rules = [{'type': 'field', 'ip': ['geoip:private'] if has_geo else ['127.0.0.0/8', '10.0.0.0/8', '192.168.0.0/16'],
              'outboundTag': 'direct'},
             {'type': 'field', 'domain': direct_domains(), 'outboundTag': 'direct'}]
    if has_geo:
        rules.append({'type': 'field', 'ip': ['geoip:ru'], 'outboundTag': 'direct'})
    return {
        'log': {'loglevel': 'warning', 'error': str(logfile)},
        'inbounds': [
            {'tag': 'socks', 'listen': '127.0.0.1', 'port': socks, 'protocol': 'socks',
             'settings': {'udp': True}, 'sniffing': {'enabled': True, 'destOverride': ['http', 'tls'], 'routeOnly': True}},
            {'tag': 'http', 'listen': '127.0.0.1', 'port': http, 'protocol': 'http',
             'sniffing': {'enabled': True, 'destOverride': ['http', 'tls'], 'routeOnly': True}}],
        'outbounds': [o, {'tag': 'direct', 'protocol': 'freedom'}, {'tag': 'block', 'protocol': 'blackhole'}],
        'routing': {'domainStrategy': 'AsIs', 'rules': rules},
    }


def test_config(outs, ports, logfile):
    """Несколько серверов в одном ядре: свой SOCKS-порт на каждый."""
    inb, obs, rules = [], [], []
    for i, (o, p) in enumerate(zip(outs, ports)):
        inb.append({'tag': f'i{i}', 'listen': '127.0.0.1', 'port': p, 'protocol': 'socks', 'settings': {'udp': False}})
        o = json.loads(json.dumps(o))
        o['tag'] = f'o{i}'
        obs.append(o)
        rules.append({'type': 'field', 'inboundTag': [f'i{i}'], 'outboundTag': f'o{i}'})
    return {'log': {'loglevel': 'error', 'error': str(logfile)}, 'inbounds': inb, 'outbounds': obs,
            'routing': {'rules': rules}}


def run(cfg, name):
    """Запускает ядро с конфигурацией cfg. -> Popen."""
    if not EXE.is_file():
        raise ValueError('ядро Xray не установлено')
    VDIR.mkdir(parents=True, exist_ok=True)
    path = VDIR / f'{name}.json'
    path.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
    out = open(VDIR / f'{name}.out', 'wb')
    try:
        return subprocess.Popen([str(EXE), 'run', '-c', str(path)], cwd=str(XDIR), stdout=out, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, creationflags=NOWIN)
    finally:
        out.close()


def check(cfg):
    """xray run -test: -> None или текст ошибки."""
    VDIR.mkdir(parents=True, exist_ok=True)
    path = VDIR / 'check.json'
    path.write_text(json.dumps(cfg, ensure_ascii=False), encoding='utf-8')
    r = subprocess.run([str(EXE), 'run', '-test', '-c', str(path)], cwd=str(XDIR), capture_output=True, timeout=30,
                       creationflags=NOWIN)
    if r.returncode == 0:
        return None
    text = (r.stdout + r.stderr).decode('utf-8', 'replace')
    lines = [x for x in text.splitlines() if 'Failed' in x or 'failed' in x or 'error' in x.lower()]
    return (lines[-1] if lines else text.strip()[-300:])[-300:]


def out_tail(name, n=400):
    try:
        return (VDIR / f'{name}.out').read_text(encoding='utf-8', errors='replace').strip()[-n:]
    except OSError:
        return ''


def wait_port(port, proc, timeout=6.0):
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            return False
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.15)
    return False


# ---------------------------------------------------------------- проверка через SOCKS5

TRACE_HOST = 'www.cloudflare.com'
_ctx = ssl.create_default_context()


class SocksError(OSError):
    pass


def _recv(s, n):
    data = b''
    while len(data) < n:
        chunk = s.recv(n - len(data))
        if not chunk:
            raise SocksError('сервер не соединил')
        data += chunk
    return data


def socks_connect(port, host, dport=443, timeout=10.0):
    """Соединение с host:dport через SOCKS5 127.0.0.1:port (имя узнаёт сервер). -> сокет, при неудаче OSError."""
    s = socket.create_connection(('127.0.0.1', port), timeout=timeout)
    try:
        s.settimeout(timeout)
        s.sendall(b'\x05\x01\x00')
        if _recv(s, 2) != b'\x05\x00':
            raise SocksError('socks')
        h = host.encode('ascii')
        s.sendall(b'\x05\x01\x00\x03' + bytes([len(h)]) + h + dport.to_bytes(2, 'big'))
        rep = _recv(s, 4)
        if rep[1] != 0:
            raise SocksError('сервер не соединил')
        _recv(s, {1: 4, 4: 16}.get(rep[3]) or _recv(s, 1)[0])   # адрес и порт из ответа не нужны
        _recv(s, 2)
        return s
    except BaseException:
        s.close()
        raise


def responds(http_port, timeout=8.0):
    """Проходит ли через HTTP-прокси хоть какой-то ответ (второе мнение к socks_trace, другой сайт)."""
    px = f'http://127.0.0.1:{http_port}'
    op = urllib.request.build_opener(urllib.request.ProxyHandler({'http': px, 'https': px}),
                                     urllib.request.HTTPSHandler(context=_ctx))
    try:
        with op.open('https://www.gstatic.com/generate_204', timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError, http.client.HTTPException):
        return False


def socks_trace(port, timeout=10.0):
    """Запрос https://www.cloudflare.com/cdn-cgi/trace через SOCKS5 127.0.0.1:port.
    -> {'ok', 'ms', 'ip', 'cc', 'err'}: время - от начала до ответа (как «реальная задержка» в v2rayN)."""
    t0 = time.perf_counter()
    try:
        with socks_connect(port, TRACE_HOST, 443, timeout) as s:
            with _ctx.wrap_socket(s, server_hostname=TRACE_HOST) as t:
                t.sendall(b'GET /cdn-cgi/trace HTTP/1.1\r\nHost: ' + TRACE_HOST.encode() + b'\r\nConnection: close\r\nUser-Agent: curl/8\r\n\r\n')
                data = b''
                while b'\r\n\r\n' not in data or b'loc=' not in data:
                    chunk = t.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                    if len(data) > 20000:
                        break
    except OSError as e:
        return {'ok': False, 'err': str(e) if isinstance(e, SocksError) else type(e).__name__}
    ms = max(int((time.perf_counter() - t0) * 1000), 1)
    text = data.decode('latin-1')
    if not text.startswith('HTTP/1.1 200'):
        return {'ok': False, 'err': text.split('\r\n', 1)[0][:60] or 'пустой ответ'}
    ip = re.search(r'^ip=([\w.:]+)', text, re.M)
    cc = re.search(r'^loc=([A-Z]{2})', text, re.M)
    return {'ok': True, 'ms': ms, 'ip': ip.group(1) if ip else '', 'cc': cc.group(1) if cc else ''}


def speed(http_port=None, seconds=8.0, size=25_000_000):
    """Задержка и скорость загрузки: через HTTP-прокси 127.0.0.1:http_port или напрямую (None).
    -> {'mbit', 'ms', 'mb'} или {'err'}."""
    px = {'http': f'http://127.0.0.1:{http_port}', 'https': f'http://127.0.0.1:{http_port}'} if http_port else {}
    op = urllib.request.build_opener(urllib.request.ProxyHandler(px), urllib.request.HTTPSHandler(context=_ctx))
    ua = {'User-Agent': 'Mozilla/5.0 skvoz'}

    def hit(url):
        t = time.perf_counter()
        try:
            with op.open(urllib.request.Request(url, headers=ua), timeout=10) as r:
                r.read(1000)
        except urllib.error.HTTPError:
            pass   # ответ пришёл - для задержки этого достаточно
        return time.perf_counter() - t
    try:
        hit('https://www.gstatic.com/generate_204')   # первое соединение - с рукопожатиями
        ms = int(min(hit('https://www.gstatic.com/generate_204') for _ in range(2)) * 1000)
        got, start = 0, time.perf_counter()
        with op.open(urllib.request.Request(f'https://speed.cloudflare.com/__down?bytes={size}', headers=ua),
                     timeout=15) as r:
            while time.perf_counter() - start < seconds:
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                got += len(chunk)
        dt = max(time.perf_counter() - start, 0.001)
        return {'mbit': round(got * 8 / dt / 1e6, 1), 'ms': max(ms, 1), 'mb': round(got / 1e6, 1)}
    except (OSError, ValueError) as e:
        return {'err': str(e)[:200]}


# ---------------------------------------------------------------- системный прокси Windows

IS = r'Software\Microsoft\Windows\CurrentVersion\Internet Settings'
BACKUP = VDIR / 'proxy-backup.json'
BYPASS = '<local>;localhost;127.*;10.*;172.16.*;192.168.*;*.ru;*.su;*.xn--p1ai'


def _reg_read():
    out = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, IS) as k:
        for name in ('ProxyEnable', 'ProxyServer', 'ProxyOverride', 'AutoConfigURL'):
            try:
                out[name] = winreg.QueryValueEx(k, name)
            except OSError:
                out[name] = None
    return out


def _reg_write(vals):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, IS, 0, winreg.KEY_SET_VALUE) as k:
        for name, v in vals.items():
            if v is None:
                try:
                    winreg.DeleteValue(k, name)
                except OSError:
                    pass
            else:
                winreg.SetValueEx(k, name, 0, v[1], v[0])
    w = ctypes.windll.wininet
    w.InternetSetOptionW(None, 39, None, 0)   # INTERNET_OPTION_SETTINGS_CHANGED
    w.InternetSetOptionW(None, 37, None, 0)   # INTERNET_OPTION_REFRESH


# Выключили компьютер или убили программу при включённом VPN: прокси Windows остался бы на мёртвом порту до
# следующего запуска Skvoz. Поэтому на время VPN в RunOnce лежит команда, которая при входе в Windows сама вернёт
# прежние настройки из .reg-файла, а если он пропал - просто выключит прокси.
RUNONCE = r'Software\Microsoft\Windows\CurrentVersion\RunOnce'
RUN_NAME = 'SkvozProxyRestore'


def _reg_file():
    return BACKUP.with_name('proxy-restore.reg')


def _reg_text(vals):
    """Настройки прокси в виде .reg-файла; None - удалить значение."""
    out = ['Windows Registry Editor Version 5.00', '', f'[HKEY_CURRENT_USER\\{IS}]']
    for name, v in vals.items():
        if v is None:
            out.append(f'"{name}"=-')
        elif v[1] == winreg.REG_DWORD:
            out.append(f'"{name}"=dword:{int(v[0]) & 0xffffffff:08x}')
        else:   # строки - байтами: не нужно экранировать кавычки, переводы строк и %переменные%
            raw = (str(v[0]) + '\0').encode('utf-16-le')
            out.append(f'"{name}"=hex({v[1]:x}):' + ','.join(f'{b:02x}' for b in raw))
    return '\r\n'.join(out) + '\r\n'


def _runonce_cmd():
    off = f'reg add "HKCU\\{IS}" /v ProxyEnable /t REG_DWORD /d 0 /f'
    cmd = f'cmd /d /c reg import "{_reg_file()}"||{off}'
    return cmd if len(cmd) <= 260 else off   # длиннее 260 знаков Windows в RunOnce не выполняет


def _runonce(cmd):
    """Записывает команду в RunOnce, None - удаляет."""
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUNONCE, 0, winreg.KEY_SET_VALUE) as k:
            if cmd:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
            else:
                winreg.DeleteValue(k, RUN_NAME)
    except FileNotFoundError:
        pass
    except OSError as e:
        log('RunOnce failed', e)


def _runonce_set():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUNONCE) as k:
            return bool(winreg.QueryValueEx(k, RUN_NAME)[0])
    except OSError:
        return False


def _backup():
    """Прежние настройки прокси ('ours' - адрес, который поставили мы) или None."""
    try:
        old = json.loads(BACKUP.read_text(encoding='utf-8'))
        return old if isinstance(old, dict) else None
    except (OSError, ValueError):
        return None


def _still_ours(old):
    """Стоит ли до сих пор наш прокси. Нет - его уже вернул RunOnce или сменил пользователь: не трогаем."""
    cur = str((_reg_read()['ProxyServer'] or [''])[0])
    return cur == old['ours'] if old.get('ours') else cur.startswith('127.0.0.1:')   # копия от версии 1.1


def proxy_on(http_port):
    ours = f'127.0.0.1:{http_port}'
    old = _backup()
    if old is None or not _still_ours(old):
        old = _reg_read()
    old['ours'] = ours
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    BACKUP.write_text(json.dumps(old), encoding='utf-8')
    _reg_file().write_bytes(b'\xff\xfe' + _reg_text({k: v for k, v in old.items() if k != 'ours'}).encode('utf-16-le'))
    _runonce(_runonce_cmd())
    _reg_write({'ProxyEnable': (1, winreg.REG_DWORD), 'ProxyServer': (ours, winreg.REG_SZ),
                'ProxyOverride': (BYPASS, winreg.REG_SZ), 'AutoConfigURL': None})


def proxy_off():
    """Возвращает прежние настройки прокси (если мы их меняли). -> True, если наш прокси был включён."""
    old = _backup()
    try:
        if old is not None:
            was = _still_ours(old)
            if was:
                _reg_write({k: tuple(v) if v else None for k, v in old.items() if k != 'ours'})
                log('system proxy restored')
        elif _runonce_set():   # папку cache очистили при включённом VPN: прежние настройки неизвестны
            was = _still_ours({})
            if was:
                _reg_write({'ProxyEnable': (0, winreg.REG_DWORD)})
                log('system proxy turned off (no backup)')
        else:
            return False
        for f in (BACKUP, _reg_file()):
            f.unlink(missing_ok=True)
        _runonce(None)
        return was
    except OSError as e:
        log('proxy restore failed', e)
        return False
