"""Стратегии обхода DPI для winws (zapret). Каждая — набор приёмов для TLS (порт 443, HTTPS).
Части для HTTP (порт 80), QUIC (UDP 443) и голоса Discord общие для всех стратегий — см. engine.build_args.

Пути к файлам фейков — относительно папки zapret\\ (там запускается winws), без пробелов и диска.
Свои стратегии можно дописать в data\\strategies.txt: строка «Название | --параметры ...».
"""
import hashlib
import os
import re

GOOGLE_TLS = '@fake/tls_clienthello_www_google_com.bin'

# id, название, параметры TLS-профиля
BUILTIN = [
    ('seqovl', 'Перекрытие (seqovl 681)',
     f'--dpi-desync=multisplit --dpi-desync-split-seqovl=681 --dpi-desync-split-pos=1 '
     f'--dpi-desync-split-seqovl-pattern={GOOGLE_TLS}'),
    ('fake-seqovl-ts', 'Фейк + перекрытие (ts)',
     f'--dpi-desync=fake,multisplit --dpi-desync-split-seqovl=681 --dpi-desync-split-pos=1 '
     f'--dpi-desync-fooling=ts --dpi-desync-repeats=8 --dpi-desync-split-seqovl-pattern={GOOGLE_TLS} '
     f'--dpi-desync-fake-tls={GOOGLE_TLS}'),
    ('fake-disorder', 'Фейк + беспорядок (badseq, md5sig)',
     '--dpi-desync=fake,multidisorder --dpi-desync-split-pos=midsld --dpi-desync-repeats=6 '
     '--dpi-desync-fooling=badseq,md5sig'),
    ('fake-disorder-google', 'Фейк Google + беспорядок',
     '--dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-repeats=11 '
     '--dpi-desync-fooling=md5sig --dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com'),
    ('fakedsplit-ts', 'Фейк + разрезанный фейк (ts)',
     f'--dpi-desync=fake,fakedsplit --dpi-desync-fakedsplit-pattern=0x00 --dpi-desync-fooling=ts '
     f'--dpi-desync-repeats=6 --dpi-desync-fake-tls={GOOGLE_TLS}'),
    ('hostfakesplit', 'Подмена имени (hostfakesplit)',
     '--dpi-desync=hostfakesplit --dpi-desync-hostfakesplit-mod=host=www.google.com,altorder=1 '
     '--dpi-desync-fooling=ts'),
    ('fake-autottl', 'Фейк с авто-TTL + беспорядок',
     '--dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-autottl=2 '
     '--dpi-desync-fooling=md5sig'),
    ('fake-badseq', 'Фейк (случайное имя, badseq)',
     '--dpi-desync=fake --dpi-desync-fooling=badseq --dpi-desync-repeats=6 '
     '--dpi-desync-fake-tls-mod=rnd,rndsni,dupsid'),
    ('disorder', 'Беспорядок без фейков',
     '--dpi-desync=multidisorder --dpi-desync-split-pos=1,sniext+1,host+1,midsld-2,midsld,midsld+2,endhost-1'),
    ('fakeddisorder-ttl', 'Разрезанный фейк, TTL 4',
     '--dpi-desync=fakeddisorder --dpi-desync-split-pos=midsld --dpi-desync-ttl=4 --dpi-desync-repeats=4'),
    ('fake-split-ttl', 'Фейк TTL 3 + разрез',
     '--dpi-desync=fake,multisplit --dpi-desync-ttl=3 --dpi-desync-split-pos=1,midsld '
     '--dpi-desync-fake-tls-mod=rnd,dupsid,sni=www.google.com'),
    ('syndata', 'Данные в SYN + разрез',
     '--dpi-desync=syndata,multisplit --dpi-desync-split-pos=1,midsld'),
]

# Опасные для процесса с правами администратора параметры: пишут файлы или читают конфиг откуда угодно.
# --wf-* задают перехват пакетов для всех профилей, --daemon уводит winws в фон (сторож решит, что он упал).
FORBIDDEN = ('--debug', '--hostlist', '--ipset', '--wf-', '--new', '--filter-', '--daemon', '--pidfile',
             '--user', '--uid', '--gid')
TOKEN_RE = re.compile(r'^--[a-z0-9-]+(=[A-Za-z0-9_.,:@+=/-]*)?$')


def check_args(text):
    """Проверяет параметры своей стратегии. -> (список параметров, None) или (None, текст ошибки)."""
    tokens = str(text or '').split()
    if not tokens:
        return None, 'пустые параметры'
    for t in tokens:
        if not TOKEN_RE.match(t):
            return None, f'непонятный параметр: {t[:60]}'
        name, _, value = t.partition('=')
        if any(name == f or name.startswith(f) for f in FORBIDDEN):
            return None, f'параметр {name} в своей стратегии нельзя'
        if (re.search(r'(?<![A-Za-z0-9])[A-Za-z]:', value) or '..' in value or value.startswith('/') or
                '@/' in value or '//' in value):
            return None, f'путь в {name} должен быть внутри папки zapret (например @fake/файл.bin)'
    if not any(t.startswith('--dpi-desync=') for t in tokens):
        return None, 'нужен параметр --dpi-desync=...'
    return tokens, None


def user_file(data_dir):
    return os.path.join(data_dir, 'strategies.txt')


def load(data_dir):
    """Все стратегии: встроенные + свои из data\\strategies.txt. -> [{'id','name','args','own','error'}]"""
    out = [{'id': i, 'name': n, 'args': a, 'own': False} for i, n, a in BUILTIN]
    try:
        with open(user_file(data_dir), encoding='utf-8-sig') as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    seen = set()
    for k, line in enumerate(lines):
        line = line.strip()
        if not line or line.startswith('#') or '|' not in line:
            continue
        name, args = (x.strip() for x in line.split('|', 1))
        name = name[:60] or f'Своя {k + 1}'
        tokens, err = check_args(args)
        # id из названия: выбранная стратегия не подменится другой, если строки в файле сдвинутся
        sid = 'own-' + hashlib.sha1(name.lower().encode('utf-8')).hexdigest()[:10]
        while sid in seen:
            sid += 'x'
        seen.add(sid)
        out.append({'id': sid, 'name': name, 'args': ' '.join(tokens or []) or args, 'own': True, 'error': err})
    return out


def find(data_dir, sid):
    for s in load(data_dir):
        if s['id'] == sid and not s.get('error'):
            return s
    return None
