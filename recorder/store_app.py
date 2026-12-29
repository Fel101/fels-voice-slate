"""The version from the Microsoft Store: this same program in a package that Windows installs, updates and removes.

tools/build_store.py makes the package. Its program folder holds an AppxManifest.xml, which is how the program knows, and
nothing can be written there. So in that version:

- the speech recognizer comes with the program, and the transcript setup only downloads a speech model;
- the model goes into the folder Windows keeps for the package, and Windows removes it with the program;
- the program leaves its place on the taskbar to Windows.

Recordings and settings are where every copy of the program keeps them (settings.py).
"""
import os
import re
import sys
from pathlib import Path

from . import settings

MANIFEST = 'AppxManifest.xml'
# Windows names a package's folder "<name>_<version>_<processor>_<resource>_<publisher id>", and its data folder
# "<name>_<publisher id>".
_PACKAGE = re.compile(r'([A-Za-z0-9.-]+)_[0-9.]+_[a-z0-9]+_[^_]*_([a-z0-9]{13})')


def packaged():
    return (settings.program_dir() / MANIFEST).is_file()


def data_dir():
    """Where this version keeps what it downloads. It is named in full, because Windows shows a packaged program a private
    copy of %LOCALAPPDATA%, and the paths in the settings are also read by programs outside the package."""
    name = _PACKAGE.fullmatch(settings.program_dir().name)
    base = os.environ.get('LOCALAPPDATA')
    if name and base:
        return Path(base) / 'Packages' / '_'.join(name.groups()) / 'LocalCache' / settings.APP_DIR
    return settings.settings_path().parent              # the package's folder as it was built, before Windows installed it


def recognizer_python():
    """The Python that has the speech recognizer: the program's own, with a console to print on."""
    return Path(sys.executable).with_name('python.exe')


def real_path(path):
    """`path` as File Explorer and other programs find it. The settings folder is a private copy too when no other version of
    this program made it first, and then the name this program uses for it leads nobody else there."""
    return Path(path).resolve() if packaged() else Path(path)
