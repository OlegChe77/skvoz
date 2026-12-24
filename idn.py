"""Кириллические домены. В SNI и в DNS имя идёт в punycode (xn--...), поэтому в списках, у winws и у Xray оно
хранится так же, а в окне показывается кириллицей.
"""
import re


def to_ascii(d):
    """«Пример.рф» -> «xn--e1afmkfd.xn--p1ai»; обычное имя - без изменений. '' - это не имя сайта."""
    d = str(d or '').strip().strip('.').lower()
    if not re.fullmatch(r'[\w.\-]+', d):
        return ''
    try:
        out = d.encode('idna').decode('ascii').lower()
    except UnicodeError:   # пустая или слишком длинная часть имени
        return ''
    return out if re.fullmatch(r'[a-z0-9._\-]+', out) else ''


def _label(m):
    try:
        u = m.group(0).encode('ascii').decode('idna')
    except UnicodeError:
        return m.group(0)
    return u if to_ascii(u) == m.group(0).lower() else m.group(0)


def to_unicode(text):
    """Все xn--... в тексте (имя или целый список) -> кириллица. Что не раскодировалось, остаётся как есть."""
    return re.sub(r'(?<![\w\-])xn--[a-z0-9\-]+', _label, str(text or ''), flags=re.I)


def fix_file(path):
    """Переводит в punycode список, сохранённый кириллицей (до версии 1.2 или правкой файла руками).
    Комментарии и непонятные строки остаются. -> True, если файл изменился."""
    try:
        with open(path, 'rb') as f:
            raw = f.read()
        if raw.isascii():
            return False
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:   # Блокнот старых Windows
            text = raw.decode('cp1251', 'replace')
        lines = [x if x.lstrip().startswith('#') else (to_ascii(x) or x) for x in text.splitlines()]
        new = ('\n'.join(lines) + ('\n' if lines else '')).encode('utf-8')
        if new == raw:
            return False
        with open(path, 'wb') as f:
            f.write(new)
        return True
    except OSError:
        return False
