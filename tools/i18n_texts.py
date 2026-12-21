"""Lists every text of the editor and keeps the language add-ons in step with it.

    python tools/i18n_texts.py            writes addons/lang_en.json (the standard file: every text, in English)
                                          and reports, for every other language add-on, the texts it is missing
                                          and the ones the editor no longer uses
    python tools/i18n_texts.py --check    only reports

Texts are found in ui/app.js (T('...') and N('...')), ui/index.html (data-t, data-t-title, data-t-ph) and core/*.py, main.py
(tr('...') and N('...')). To translate the editor, copy lang_en.json to lang_<code>.json, change "language" and
put the translation in each value (docs/ADDONS.md).
"""
import ast
import glob
import json
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
ADDONS = os.path.join(ROOT, 'addons')

JS_STR = r"""'((?:\\.|[^'\\])*)'|"((?:\\.|[^"\\])*)"|`((?:\\.|[^`\\$])*)`"""


def _js_unescape(s):
    return re.sub(r'\\(.)', lambda m: {'n': '\n', 't': '\t'}.get(m.group(1), m.group(1)), s)


def texts():
    out = {}
    js = open(os.path.join(ROOT, 'ui', 'app.js'), encoding='utf-8').read()
    for m in re.finditer(r'(?<![\w.$])[TN]\(\s*(?:%s)' % JS_STR, js):
        out.setdefault(_js_unescape(next(g for g in m.groups() if g is not None)), 'app.js')
    html = open(os.path.join(ROOT, 'ui', 'index.html'), encoding='utf-8').read()
    for m in re.finditer(r'data-t(?:-title|-ph)?="([^"]*)"', html):
        out.setdefault(m.group(1).replace('&quot;', '"').replace('&amp;', '&'), 'index.html')
    for p in sorted(glob.glob(os.path.join(ROOT, 'core', '*.py'))) + [os.path.join(ROOT, 'main.py')]:
        for n in ast.walk(ast.parse(open(p, encoding='utf-8').read())):
            if isinstance(n, ast.Call) and getattr(n.func, 'id', None) in ('tr', 'N') and n.args \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                out.setdefault(n.args[0].value, os.path.basename(p))
    return out


def main():
    check = '--check' in sys.argv
    found = texts()
    print('%d texts' % len(found))
    std = os.path.join(ADDONS, 'lang_en.json')
    if not check:
        try:
            with open(std, encoding='utf-8') as f:
                head = {k: v for k, v in json.load(f).items() if k != 'texts'}
        except FileNotFoundError:
            head = {'name': 'English', 'version': '1.0', 'author': 'Wartales Character Editor',
                    'language': {'code': 'en', 'name': 'English', 'game_language': 'en', 'flag': 'lang_en.svg'}}
        with open(std, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(dict(head, texts={k: k for k in found}), f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('wrote', os.path.relpath(std, ROOT))
    bad = False
    for p in sorted(glob.glob(os.path.join(ADDONS, 'lang_*.json'))):
        if os.path.samefile(p, std):
            continue
        with open(p, encoding='utf-8-sig') as f:
            tx = json.load(f).get('texts') or {}
        missing = [k for k in found if not tx.get(k)]
        extra = [k for k in tx if k not in found]
        wrong = [k for k in found if tx.get(k) and tx[k].count('%s') + tx[k].count('%d') != k.count('%s') + k.count('%d')]
        print('%s: %d missing, %d no longer used, %d with a different number of %%s' %
              (os.path.basename(p), len(missing), len(extra), len(wrong)))
        for what, ks in (('missing', missing), ('no longer used', extra), ('different %s', wrong)):
            for k in ks[:40]:
                print('   %s: %s' % (what, k[:110]))
        bad = bad or bool(missing or wrong)
    return 1 if check and bad else 0


if __name__ == '__main__':
    sys.exit(main())
