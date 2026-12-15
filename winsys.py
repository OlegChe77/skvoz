"""Системное: права администратора, задача Планировщика (автозапуск и запуск без запроса UAC),
защищённый DNS (DoH) в браузерах через их политики."""
import ctypes
import getpass
import os
import subprocess
import sys
import tempfile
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
