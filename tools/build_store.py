"""Build the Microsoft Store package: the installer's program folder with the speech recognizer, a manifest and icons, as .msix.

    python tools/build_store.py                         into build-store/: the folder `app` and Fels-Voice-Slate-<version>.msix
    python tools/build_store.py --name N --publisher P --publisher-name D       the identity Partner Center gave
    python tools/build_store.py --unsigned              an identity Windows installs without a signature, to try it here (below)

The Store signs the package itself, so this one is not signed, and Windows does not install it by a double click. To try it on
your own computer, build it with --unsigned and run this in a PowerShell opened as administrator (Windows 11):

    Add-AppxPackage -AllowUnsigned build-store\\Fels-Voice-Slate-<version>-unsigned.msix

A package cannot change its own folder or fetch new parts of the program, so it brings the speech recognizer, and only the
speech model is downloaded (recorder/store_app.py). It needs `uv`, as the installer does, and makeappx, makepri and mt from
the Windows SDK.
"""
import argparse
import os
import re
import shutil
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import build_installer as base

ROOT = base.ROOT
MANIFEST = ROOT / 'installer' / 'AppxManifest.xml'
KITS = Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Windows Kits' / '10' / 'bin'
NAME, PUBLISHER, PUBLISHER_NAME = 'Fel101.VoiceSlate', 'CN=Fel101', 'Fel101'            # stand-ins: a package for the Store takes the real ones
UNSIGNED = 'OID.2.25.311729368913984317654407730594956997722=1'      # what marks a package that may be installed unsigned
# `python -m recorder` finds the program beside the python folder, whatever folder Windows starts it in.
PATH_FILE, PATH_LINE = 'voice-slate.pth', '..\\..\\..\n'
# What makes environments and installs into them: nothing in a package can do either.
NOT_IN_A_PACKAGE = ('setup-transcripts.bat', 'requirements.txt', 'requirements-asr.txt', 'python/Lib/ensurepip', 'python/Lib/venv',
                    'python/Lib/ctypes/macholib', 'python/Lib/site-packages/setuptools/*.exe',
                    'python/DLLs/tcl86t.dll', 'python/DLLs/tk86t.dll', 'python/DLLs/_tkinter.pyd', 'python/DLLs/_test*.pyd',
                    'python/DLLs/_ctypes_test.pyd')

# PyAV brings video codecs under the GPL (x264, x265), and the program reads its WAV files without it (recorder/asr_worker.py).
# The other is NVIDIA's, for graphics cards, and drafts are made on the processor.
NOT_PASSED_ON = ('python/Lib/site-packages/av', 'python/Lib/site-packages/av.libs', 'python/Lib/site-packages/av-*.dist-info',
                 'python/Lib/site-packages/ctranslate2/cudnn64_9.dll')
STAND_IN = '"""Not PyAV: an empty module in its place. See without_pyav in recorder/asr_worker.py."""\n'

ICONS = """
import sys
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication
from recorder.ui import icons
app, out = QApplication(['icons', '-platform', 'offscreen']), Path(sys.argv[1])
out.mkdir()
def draw(name, side, fill=1.0):
    picture, inner = QPixmap(side, side), round(side * fill)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.drawPixmap((side - inner) // 2, (side - inner) // 2, icons.app_pixmap(inner))
    painter.end()
    assert picture.save(str(out / name), 'PNG')
for scale in (100, 125, 150, 200, 400):
    draw(f'StoreLogo.scale-{scale}.png', round(50 * scale / 100))
    draw(f'Square44x44Logo.scale-{scale}.png', round(44 * scale / 100))
    draw(f'Square150x150Logo.scale-{scale}.png', round(150 * scale / 100), 0.6)
for side in (16, 20, 24, 30, 32, 36, 40, 48, 60, 64, 72, 80, 96, 256):          # the taskbar and lists, without a plate behind it
    for form in ('', '_altform-unplated', '_altform-lightunplated'):
        draw(f'Square44x44Logo.targetsize-{side}{form}.png', side)
"""
SMOKE = """
import sys
import faster_whisper, ctranslate2, onnxruntime
from recorder import asr_worker, store_app
assert asr_worker.without_pyav()
assert store_app.packaged(), 'the program does not know that it is a package'
assert store_app.recognizer_python().is_file()
print('the recognizer loads')
"""


def tool(name):
    """makeappx, makepri or mt, from the newest Windows SDK on this computer."""
    found = sorted((path for path in KITS.glob(f'10.*/x64/{name}.exe')),
                   key=lambda path: [int(part) for part in path.parent.parent.name.split('.')])
    if not found:
        sys.exit(f'{name}.exe was not found. Install the Windows SDK (winget install Microsoft.WindowsSDK.10.0.26100).')
    return found[-1]


def manifest(name, publisher, publisher_name):
    values = {'name': name, 'publisher': publisher, 'publisher_name': publisher_name, 'version': base.version()}
    return re.sub(r'\{(\w+)\}', lambda match: escape(values[match[1]], {'"': '&quot;'}), MANIFEST.read_text(encoding='utf-8'))


SHARP = ('<dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>'
         '<dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>')


def declare_sharp(text):
    """A program's own manifest with the line that says it draws sharply on high-resolution screens."""
    if text.count('</windowsSettings>') != 1:
        sys.exit("The manifest inside pythonw.exe is not the one this tool knows, so it cannot say that the window is sharp.")
    return text if '<dpiAwareness' in text else text.replace('</windowsSettings>', SHARP + '</windowsSettings>')


def mark_sharp(python, work):
    """Qt draws the window sharply whatever this file says, but Microsoft's certification reads it from the file."""
    program, declared = python / 'pythonw.exe', work / 'pythonw.manifest'
    base.run([tool('mt'), '-nologo', f'-inputresource:{program};#1', f'-out:{declared}'])
    declared.write_text(declare_sharp(declared.read_text(encoding='utf-8-sig')), encoding='utf-8')
    base.run([tool('mt'), '-nologo', '-manifest', declared, f'-outputresource:{program};#1'])


def index_icons(app, work):
    """resources.pri, which tells Windows which size of an icon is which. Made from the icons alone: the rest of the folder has
    names that would read as languages."""
    icons, config = work / 'icons', work / 'priconfig.xml'
    icons.mkdir()
    shutil.copytree(app / 'Assets', icons / 'Assets')
    base.run([tool('makepri'), 'createconfig', '/cf', config, '/dq', 'en-US', '/pv', '10.0.0', '/o'])
    text = config.read_text(encoding='utf-8')
    config.write_text(re.sub(r'<packaging>.*?</packaging>', '', text, flags=re.S), encoding='utf-8')      # one file: splitting is for bundles
    base.run([tool('makepri'), 'new', '/pr', icons, '/cf', config, '/mn', app / 'AppxManifest.xml', '/of', app / 'resources.pri', '/o'])


def build(work, name, publisher, publisher_name):
    if work.exists():
        shutil.rmtree(work)
    app = work / 'app'
    app.mkdir(parents=True)
    python = base.fetch_python(work)
    base.install_packages(python, 'requirements.txt', 'requirements-asr.txt')
    base.prune(python)
    base.copy_program(app)
    for extra in [path for pattern in NOT_IN_A_PACKAGE + NOT_PASSED_ON for path in app.glob(pattern)]:
        base.remove(extra)
    (python / 'Lib' / 'site-packages' / 'av').mkdir()
    (python / 'Lib' / 'site-packages' / 'av' / '__init__.py').write_text(STAND_IN, encoding='utf-8')
    (python / 'Lib' / 'site-packages' / PATH_FILE).write_text(PATH_LINE, encoding='utf-8')
    (app / 'AppxManifest.xml').write_text(manifest(name, publisher, publisher_name), encoding='utf-8')
    base.compile_program(python, app)
    mark_sharp(python, work)
    start = [python / 'python.exe', '-E', '-s', '-P', '-c']
    base.run([*start, ICONS, app / 'Assets'], cwd=work)
    base.smoke_test(python, app, work)
    base.run([*start, SMOKE], cwd=work)
    index_icons(app, work)
    if codecs := [path.name for path in app.rglob('*') if re.search(r'x26[45]', path.name)]:
        sys.exit(f'The package has codecs under the GPL, which it must not pass on: {codecs}')
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--work', default=str(ROOT / 'build-store'), help='the folder to build in')
    parser.add_argument('--name', default=NAME, help='the package name Partner Center gave')
    parser.add_argument('--publisher', default=PUBLISHER, help='the publisher Partner Center gave: CN=...')
    parser.add_argument('--publisher-name', default=PUBLISHER_NAME, help='the publisher name customers see')
    parser.add_argument('--unsigned', action='store_true', help='for trying it on your own computer without a certificate')
    args = parser.parse_args()
    work = Path(args.work).resolve()
    publisher = f'{args.publisher}, {UNSIGNED}' if args.unsigned else args.publisher
    app = build(work, args.name, publisher, args.publisher_name)
    made = work / f'Fels-Voice-Slate-{base.version()}{"-unsigned" if args.unsigned else ""}.msix'
    base.run([tool('makeappx'), 'pack', '/o', '/h', 'SHA256', '/d', app, '/p', made])
    print(f'The package is {made}: {made.stat().st_size // (1 << 20)} MB, {base.size_of(app)} MB installed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
