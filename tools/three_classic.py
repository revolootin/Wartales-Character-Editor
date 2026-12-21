"""Turns the ES modules of ui/vendor/three into ordinary scripts (one global: THREE), as WebView2 does not load modules
from a file:// page and the editor must not open a local web server. Run once after updating three.js:

    python tools/three_classic.py <folder with three.module.min.js and OrbitControls.js>
"""
import os
import re
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'ui', 'vendor', 'three')


def read(name):
    with open(os.path.join(sys.argv[1], name), encoding='utf-8') as f:
        return f.read()


def write(name, text):
    with open(os.path.join(OUT, name), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def names(block, sep):
    """'a as B, C' -> 'B: a, C: C' (export) or 'a: B' (import)"""
    out = []
    for x in filter(None, (x.strip() for x in block.split(','))):
        a, _, b = x.partition(' as ')
        out.append(sep(a.strip(), (b or a).strip()))
    return ', '.join(out)


s = read('three.module.min.js')
m = re.search(r'export\s*\{([^{}]*)\};?\s*$', s)
assert m and not re.search(r'(^|[;}])\s*(import|export)[\s{*]', s[:m.start()]), 'unexpected three.js layout'
lic = re.match(r'/\*\*.*?\*/\n', s, re.S).group(0)
write('three.min.js', lic + "globalThis.THREE = (() => {\n'use strict';\n" + s[len(lic):m.start()]
      + '\nreturn {' + names(m.group(1), lambda a, b: b + ': ' + a) + '};\n})();\n')

s = read('OrbitControls.js')
s, n = re.subn(r"import\s*\{([^{}]*)\}\s*from\s*'[^']*';", lambda m: 'const {' + names(m.group(1), lambda a, b: a + ': ' + b)
               + '} = THREE;', s)
s, k = re.subn(r'export\s*\{\s*OrbitControls\s*\};?', 'THREE.OrbitControls = OrbitControls;', s)
assert n == k == 1, 'unexpected OrbitControls layout'
write('OrbitControls.js', "(() => {\n'use strict';\n" + s + '\n})();\n')
