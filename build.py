"""Builds dist/WartalesCharacterEditor.exe (one file) and puts the addons folder and docs next to it."""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(HERE, os.environ.get('CHAREDITOR_DIST', 'dist'))


def main():
    sep = ';' if os.name == 'nt' else ':'
    cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed',
           '--name', 'WartalesCharacterEditor', '--icon', os.path.join(HERE, 'assets', 'icon.ico'),
           '--distpath', DIST, '--workpath', os.path.join(HERE, 'build'), '--specpath', os.path.join(HERE, 'build'),
           '--paths', os.path.join(HERE, 'core'),
           '--add-data', '%s%sui' % (os.path.join(HERE, 'ui'), sep),
           '--hidden-import', 'webview.platforms.edgechromium', '--hidden-import', 'webview.platforms.winforms',
           '--hidden-import', 'clr',
           os.path.join(HERE, 'main.py')]
    for m in ('api', 'addons', 'edit', 'gamedata', 'hxs', 'invops', 'ops', 'recruit', 'save', 'traitrules', 'classrules', 'wtsave', 'hmd', 'preview', 'skillsrc', 'i18n', 'banner', 'itemstats', 'itemsrc', 'mapitems', 'pakfile', 'unmod', 'bench', 'changes', 'wages', 'dismiss', 'backups', 'oneapp', 'origin', 'order', 'horseman', 'spec', 'wanted', 'gear', 'support'):
        cmd[-1:-1] = ['--hidden-import', m]
    subprocess.check_call(cmd, cwd=HERE)
    os.makedirs(os.path.join(DIST, 'addons'), exist_ok=True)
    for f in os.listdir(os.path.join(HERE, 'addons')):
        shutil.copy2(os.path.join(HERE, 'addons', f), os.path.join(DIST, 'addons', f))
    shutil.copy2(os.path.join(HERE, 'README.md'), os.path.join(DIST, 'README.md'))
    os.makedirs(os.path.join(DIST, 'docs'), exist_ok=True)
    shutil.copy2(os.path.join(HERE, 'docs', 'ADDONS.md'), os.path.join(DIST, 'docs', 'ADDONS.md'))
    print('built', os.path.join(DIST, 'WartalesCharacterEditor.exe'))


if __name__ == '__main__':
    main()
