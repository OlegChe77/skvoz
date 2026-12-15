"""Системное: права администратора, задача Планировщика (автозапуск и запуск без запроса UAC),
защищённый DNS (DoH) в браузерах через их политики."""
import base64
import ctypes
import getpass
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import winreg
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.abspath(__file__))
TASK = 'Skvoz'
NOWIN = 0x08000000


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def pythonw():
    p = os.path.join(ROOT, 'python', 'pythonw.exe')
    return p if os.path.exists(p) else sys.executable.replace('python.exe', 'pythonw.exe')


def _run(args, timeout=20):
    r = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NOWIN)
    out = (r.stdout + r.stderr).decode('cp866', 'replace')
    return r.returncode, out


def tcp_timestamps():
    """Включены ли в Windows метки времени TCP (RFC 1323)? Без них не работает --dpi-desync-fooling=ts.
    -> True / False / None (не удалось узнать)."""
    try:
        out = _run(['netsh', 'interface', 'tcp', 'show', 'global'])[1]
    except Exception:
        return None
    for line in out.splitlines():
        if '1323' in line and ':' in line:
            val = line.rsplit(':', 1)[1].strip().lower()
            if val.startswith(('enabled', 'включ')):
                return True
            if val.startswith(('disabled', 'отключ', 'выключ')):
                return False
    return None


# ---------------------------------------------------------------- Планировщик заданий

def task_exists():
    try:
        return _run(['schtasks', '/query', '/tn', TASK])[0] == 0
    except Exception:
        return False


def task_info():
    """{'exists', 'logon'} - есть ли задача и стоит ли у неё запуск при входе."""
    try:
        code, out = _run(['schtasks', '/query', '/tn', TASK, '/xml'])
    except Exception:
        return {'exists': False, 'logon': False}
    return {'exists': code == 0, 'logon': code == 0 and '<LogonTrigger>' in out}


def _user():
    dom = os.environ.get('USERDOMAIN') or ''
    name = os.environ.get('USERNAME') or getpass.getuser()
    return f'{dom}\\{name}' if dom else name


def task_set(logon):
    """Создаёт/заменяет задачу: запуск программы с наивысшими правами (без окна UAC);
    logon=True - ещё и при входе в Windows. Нужны права администратора. -> None или текст ошибки."""
    user = escape(_user())
    trigger = (f'<Triggers><LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId>'
               f'<Delay>PT10S</Delay></LogonTrigger></Triggers>') if logon else '<Triggers/>'
    xml = f'''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Skvoz: обход блокировок (zapret). Запуск без запроса прав.</Description></RegistrationInfo>
  {trigger}
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType>
    <RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{escape(pythonw())}</Command>
    <Arguments>"{escape(os.path.join(ROOT, 'skvoz.py'))}" --background</Arguments>
    <WorkingDirectory>{escape(ROOT)}</WorkingDirectory>
  </Exec></Actions>
</Task>'''
    fd, path = tempfile.mkstemp(suffix='.xml')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(xml.encode('utf-16'))
        code, out = _run(['schtasks', '/create', '/tn', TASK, '/xml', path, '/f'])
        return None if code == 0 else out.strip()[:300] or 'schtasks: ошибка'
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def task_delete():
    if not task_exists():
        return None
    code, out = _run(['schtasks', '/delete', '/tn', TASK, '/f'])
    return None if code == 0 else out.strip()[:300]


def task_root():
    """Папка программы, которую запускает задача ('' - не разобрать, None - задачи нет).
    Задача, созданная из другой копии Skvoz, запустит не тот сервер."""
    try:
        code, out = _run(['schtasks', '/query', '/tn', TASK, '/xml'])
    except Exception:
        return None
    if code:
        return None
    i, j = out.find('<WorkingDirectory>'), out.find('</WorkingDirectory>')
    if i < 0 or j < i:
        return ''
    return out[i + 18:j].replace('&amp;', '&').replace('&apos;', "'").replace('&quot;', '"').strip()


def task_is_ours():
    r = task_root()
    return bool(r) and os.path.normcase(os.path.normpath(r)) == os.path.normcase(os.path.normpath(ROOT))


def task_run():
    """Запустить программу через задачу (с правами, без окна UAC). -> True, если задача есть и запущена."""
    try:
        return _run(['schtasks', '/run', '/tn', TASK])[0] == 0
    except Exception:
        return False


# ---------------------------------------------------------------- защищённый DNS в браузерах

DOH_TEMPLATES = 'https://cloudflare-dns.com/dns-query https://dns.google/dns-query'
CHROMIUM = {'Edge': r'SOFTWARE\Policies\Microsoft\Edge', 'Chrome': r'SOFTWARE\Policies\Google\Chrome',
            'Yandex': r'SOFTWARE\Policies\YandexBrowser'}
FIREFOX = r'SOFTWARE\Policies\Mozilla\Firefox\DNSOverHTTPS'


def _get(key, name):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def doh_status():
    """Включён ли наш DoH в политиках браузеров (по Edge - он есть всегда)."""
    return {'on': _get(CHROMIUM['Edge'], 'DnsOverHttpsMode') is not None and
            _get(CHROMIUM['Edge'], 'DnsOverHttpsTemplates') == DOH_TEMPLATES}


def doh_set(on):
    """Включает/выключает DNS-over-HTTPS в Edge, Chrome, Яндекс.Браузере и Firefox (режим «автоматически»:
    если DoH недоступен, браузер вернётся к обычному DNS). Нужны права администратора. -> None или ошибка."""
    try:
        for key in CHROMIUM.values():
            if on:
                with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.SetValueEx(k, 'DnsOverHttpsMode', 0, winreg.REG_SZ, 'automatic')
                    winreg.SetValueEx(k, 'DnsOverHttpsTemplates', 0, winreg.REG_SZ, DOH_TEMPLATES)
            else:
                _del_values(key, ('DnsOverHttpsMode', 'DnsOverHttpsTemplates'))
        if on:
            with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, FIREFOX, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, 'Enabled', 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(k, 'ProviderURL', 0, winreg.REG_SZ, 'https://cloudflare-dns.com/dns-query')
                winreg.SetValueEx(k, 'Fallback', 0, winreg.REG_DWORD, 1)
        else:
            _del_values(FIREFOX, ('Enabled', 'ProviderURL', 'Fallback'))
        return None
    except OSError as e:
        return f'не получилось изменить политики браузеров: {e}'


def _del_values(key, names):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
            for n in names:
                try:
                    winreg.DeleteValue(k, n)
                except OSError:
                    pass
    except OSError:
        return
    # пустые ключи политик, которые создали мы сами, убираем (вплоть до SOFTWARE\Policies)
    while key.count('\\') > 1:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                subkeys, values, _ = winreg.QueryInfoKey(k)
            if subkeys or values:
                return
            winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, key)
        except OSError:
            return
        key = key.rsplit('\\', 1)[0]


# ---------------------------------------------------------------- Защитник Windows

_PS_UTF8 = '[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ErrorActionPreference="Stop";$ProgressPreference="SilentlyContinue";'
_def_cache = {'t': 0.0, 'path': None, 'val': None, 'busy': False}


def _ps(script, timeout=60):
    """PowerShell-скрипт через -EncodedCommand (путь с кириллицей и пробелом не портится). -> (код, stdout, stderr)."""
    enc = base64.b64encode((_PS_UTF8 + script).encode('utf-16-le')).decode()
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                        '-EncodedCommand', enc], capture_output=True, timeout=timeout, creationflags=NOWIN)
    return r.returncode, r.stdout.decode('utf-8', 'replace').strip(), r.stderr.decode('utf-8', 'replace').strip()


def _ps_str(s):
    return "'" + s.replace("'", "''") + "'"


def _covers(excl, path):
    """Исключение excl (папка) покрывает path?"""
    a = os.path.normcase(os.path.normpath(excl.strip().rstrip('\\/')))
    b = os.path.normcase(os.path.normpath(path))
    return b == a or b.startswith(a + os.sep)


def defender_status(path):
    """Защитник Windows: {'active': работает ли его антивирус, 'excluded': папка path в исключениях (None - не
    узнать: нужны права администратора)}. Если стоит другой антивирус, Защитник выключен или пассивен."""
    code, out, err = _ps(
        '$s=Get-MpComputerStatus;$m=[string]$s.AMRunningMode;'
        '$on=[bool]($s.AMServiceEnabled -and $s.AntivirusEnabled -and ($m -eq "" -or $m -eq "Normal"));'
        '$ex=$null;if($on){try{$ex=@((Get-MpPreference).ExclusionPath)}catch{}};'
        '@{on=$on;mode=$m;ex=$ex}|ConvertTo-Json -Compress', 30)
    try:
        j = json.loads(out.splitlines()[-1])
    except (ValueError, IndexError):
        return {'active': False, 'excluded': None, 'error': (err or out)[-200:]}
    ex = [x for x in (j.get('ex') or []) if isinstance(x, str)]
    if any(x.startswith('N/A') for x in ex):   # без прав администратора список исключений не показывают
        excluded = None
    else:
        excluded = any(_covers(x, path) for x in ex) if j.get('on') else None
    return {'active': bool(j.get('on')), 'excluded': excluded}


def defender_cached(path, max_age=120):
    """Последнее известное состояние Защитника (None - ещё не знаем); устаревшее обновляется в фоне."""
    c = _def_cache
    if c['path'] != path:
        c.update(path=path, val=None, t=0.0)
    if time.time() - c['t'] > max_age and not c['busy']:
        c['busy'] = True

        def run():
            try:
                c['val'] = defender_status(path)
            except Exception as e:
                c['val'] = {'active': False, 'excluded': None, 'error': str(e)[:200]}
            finally:
                c['t'], c['busy'] = time.time(), False
        threading.Thread(target=run, daemon=True, name='defender').start()
    return c['val']


def defender_exclude(path):
    """Добавляет папку в исключения Защитника Windows. -> None или текст ошибки."""
    st = defender_status(path)
    if not st['active']:
        return 'Защитник Windows не работает (стоит другой антивирус) — добавьте папку в исключения своего антивируса.'
    if not st['excluded']:
        code, out, err = _ps('Add-MpPreference -ExclusionPath ' + _ps_str(path), 60)
        if code:
            out = err or out
            low = out.lower()
            if 'denied' in low or '0x80070005' in low or 'отказано' in low:
                return 'Нет прав администратора, чтобы изменить исключения Защитника Windows.'
            return 'Защитник Windows не принял исключение: ' + (out.splitlines() or [''])[-1][:200]
    st = defender_status(path)
    _def_cache.update(path=path, val=st, t=time.time())
    if st['excluded'] is False:
        return ('Защитник Windows не сохранил исключение (возможно, им управляет организация или включена '
                'защита от подделки). Добавьте папку вручную: Безопасность Windows → Защита от вирусов → Исключения.')
    return None
