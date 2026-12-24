"""Сборка архивов релиза в dist\\:
  skvoz.zip         - для первой установки: программа + python\\ (+ zapret\\, если установлен) в папке Skvoz\\
  skvoz-update.zip  - для самообновления: только файлы программы (без python\\, zapret\\, data\\, cache\\)
  Skvoz\\           - то же, что skvoz.zip, но готовой папкой (её data\\ и cache\\ сохраняются)
Запуск: python\\python.exe tools\\build_zip.py"""
import os
import shutil
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
PROGRAM = ['skvoz.py', 'launcher.py', 'splash.py', 'engine.py', 'probe.py', 'strategies.py', 'winsys.py', 'updater.py', 'vpn.py', 'xray.py', 'qr.py', 'idn.py',
           'VERSION', 'launch.vbs', 'Skvoz.bat', 'start.ps1', 'README.md', 'LICENSE', 'THIRD_PARTY.md',
           'web', 'lists', 'tools/get_python.ps1']
SKIP_DIRS = {'__pycache__'}


def walk(rel):
    p = os.path.join(ROOT, rel)
    if os.path.isfile(p):
        yield rel
        return
    for base, dirs, files in os.walk(p):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if not f.endswith('.pyc'):
                yield os.path.relpath(os.path.join(base, f), ROOT)


def build(name, parts):
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, name)
    n = 0
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for part in parts:
            if not os.path.exists(os.path.join(ROOT, part)):
                continue
            for rel in walk(part):
                z.write(os.path.join(ROOT, rel), 'Skvoz/' + rel.replace('\\', '/'))
                n += 1
    print(f'{out}: {n} files, {os.path.getsize(out) // 1024} KB')


KEEP_DIR = ('data', 'cache')   # в готовой папке это настройки и кэш рабочей копии (на неё ведёт ярлык): переносим


def build_dir(name, parts):
    """То же, что skvoz.zip, но готовой папкой dist\\<name>. Собирается рядом (<name>.new) и подменяет старую
    переименованием: если копия из dist\\<name> запущена, старая папка остаётся целой, а сборка сообщает об этом."""
    out = os.path.join(DIST, name)
    new, old = out + '.new', out + '.old'
    for d in (new, old):
        if os.path.exists(d):
            shutil.rmtree(d)
    n, kept = 0, []
    for part in parts:
        if not os.path.exists(os.path.join(ROOT, part)):
            continue
        for rel in walk(part):
            dst = os.path.join(new, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(ROOT, rel), dst)
            n += 1
    if os.path.exists(out):
        try:
            os.rename(out, old)
        except OSError as e:
            shutil.rmtree(new, ignore_errors=True)
            raise SystemExit(f'{out} занята ({e.strerror}): закройте Skvoz из этой папки (и его окно) и соберите снова. '
                             'Архивы собраны.')
        for k in KEEP_DIR:
            if os.path.isdir(os.path.join(old, k)):
                os.replace(os.path.join(old, k), os.path.join(new, k))
                kept.append(k)
    os.rename(new, out)
    shutil.rmtree(old, ignore_errors=True)
    print(f'{out}: {n} files' + (f' (из прежней папки перенесены: {", ".join(kept)})' if kept else ''))


if __name__ == '__main__':
    build('skvoz-update.zip', PROGRAM)
    build('skvoz.zip', PROGRAM + ['python', 'zapret', 'xray'])
    build_dir('Skvoz', PROGRAM + ['python', 'zapret', 'xray'])
