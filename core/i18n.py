"""Texts of the editor itself, in the chosen language. Game texts (names, descriptions) come from the game's own files.

Each language is an add-on (addons/lang_<code>.json, see docs/ADDONS.md):

{
  "name": "English", "version": "1.0", "author": "...",
  "language": {"code": "en", "name": "English", "game_language": "en", "flag": "lang_en.svg"},
  "texts": {"English text of the editor": "the same text in this language", ...}
}

Keys are the editor's English texts; %s in a text is filled in by the editor (keep every %s, in order).
A text that is missing or empty is shown in English. game_language picks the game's texts (de, en, es, fr, ko, pl,
pt-BR, ru, zh); the flag is a picture (SVG or PNG) next to the JSON file.
"""
import base64
import json
import os
import re

import addons

_texts = {}
_code = None


def N(text):
    """Marks a text that is translated where it is shown, with tr(variable) (so tools/i18n_texts.py finds it)."""
    return text


# The interface puts the texts into its HTML: a language add-on may use only these tags, and any other '<' is
# shown as a plain character, so a text can never add a script or an element to the editor (add-ons run no code).
SAFE_TAG = re.compile(r'<(/?b|br\s*/?)>', re.I)


def clean(text):
    out, pos = [], 0
    for m in SAFE_TAG.finditer(text):
        out.append(text[pos:m.start()].replace('<', '\u2039'))
        out.append(m.group(0))
        pos = m.end()
    out.append(text[pos:].replace('<', '\u2039'))
    return ''.join(out)


def tr(text, *args):
    """The text in the current language; with args, %s is filled in."""
    r = _texts.get(text) or text
    if args:
        try:
            return r % args
        except (TypeError, ValueError):
            return text % args
    return r


def languages():
    """Language add-ons: [{code, name, game_language, flag (data URL or None), texts, file, error?}]."""
    out, seen = [], set()
    for a in addons._read_all():
        lang = a.get('language')
        if not isinstance(lang, dict) or not lang.get('code') or lang['code'] in seen:
            continue
        seen.add(lang['code'])
        flag = None
        f = lang.get('flag')
        if f:
            p = os.path.join(addons.folder(), os.path.basename(f))
            mime = {'.svg': 'image/svg+xml', '.png': 'image/png'}.get(os.path.splitext(p)[1].lower())
            if mime and os.path.isfile(p):
                with open(p, 'rb') as fh:
                    flag = 'data:%s;base64,%s' % (mime, base64.b64encode(fh.read()).decode())
        texts = a.get('texts') if isinstance(a.get('texts'), dict) else {}
        out.append({'code': str(lang['code']), 'name': str(lang.get('name') or lang['code']),
                    'game_language': str(lang.get('game_language') or 'en'), 'flag': flag,
                    'texts': {str(k): clean(str(v)) for k, v in texts.items() if v}, 'file': a['_file']})
    return out


def _settings_path():
    return os.path.join(os.path.dirname(addons.folder()), 'cache', 'settings.json')


def setting(key, default=None):
    """One value of the editor's own settings (cache/settings.json next to the editor)."""
    try:
        with open(_settings_path(), encoding='utf-8') as f:
            return json.load(f).get(key, default)
    except Exception:
        return default


def save_setting(key, value):
    p = _settings_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            if not isinstance(d, dict):
                d = {}
        except Exception:
            d = {}
        d[key] = value
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(d, f)
    except OSError:
        pass


def use(code, langs=None):
    """Switch to a language (by code); falls back to English, then to the first language. Returns its entry or None."""
    global _texts, _code
    langs = languages() if langs is None else langs
    pick = next((l for l in langs if l['code'] == code), None) or next((l for l in langs if l['code'] == 'en'), None) \
        or (langs[0] if langs else None)
    _texts = pick['texts'] if pick else {}
    _code = pick['code'] if pick else None
    return pick


def current():
    return _code


def texts():
    return dict(_texts)


def public(langs):
    """What the interface needs to draw the language buttons."""
    return [{'code': l['code'], 'name': l['name'], 'flag': l['flag']} for l in langs]
