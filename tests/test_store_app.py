"""The version from the Microsoft Store: what the program does differently inside a package (recorder/store_app.py), and the
package tools/build_store.py makes. Building it takes minutes and the Windows SDK, so that is left to the tool, which starts the
window and the recognizer from what it built."""
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from recorder import asr_setup, launch, settings, store_app, transcript
from test_asr_setup import Machine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import build_store  # noqa: E402

FOLDER = 'Fel101.VoiceSlate_1.2.0.0_x64__abcdefghjk123'


@pytest.fixture
def package(tmp_path, monkeypatch):
    """The program folder is one Windows installed from the Store. No real commands are run."""
    folder = tmp_path / 'WindowsApps' / FOLDER
    folder.mkdir(parents=True)
    (folder / store_app.MANIFEST).write_text('<Package/>', encoding='utf-8')
    monkeypatch.setattr(settings, 'program_dir', lambda: folder)
    monkeypatch.setenv(settings.ENV_VAR, str(tmp_path / 'settings' / 'settings.json'))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'Local'))
    python = tmp_path / 'python.exe'
    python.write_bytes(b'')
    monkeypatch.setattr(sys, 'executable', str(tmp_path / 'pythonw.exe'))
    pretend = Machine(folder)
    pretend.installed = True                            # the recognizer came with the package
    monkeypatch.setattr(subprocess, 'run', pretend.run)
    pretend.own_python, pretend.data = python, tmp_path / 'Local/Packages/Fel101.VoiceSlate_abcdefghjk123/LocalCache/Fels Voice Slate'
    return pretend


def test_a_copy_of_this_repository_is_not_a_package():
    assert not store_app.packaged()


def test_what_it_downloads_goes_where_windows_removes_it_with_the_program(package):
    assert store_app.packaged() and store_app.data_dir() == package.data


def test_a_package_folder_windows_has_not_installed_keeps_it_beside_the_settings(package, tmp_path, monkeypatch):
    built = tmp_path / 'app'
    built.mkdir()
    (built / store_app.MANIFEST).touch()
    monkeypatch.setattr(settings, 'program_dir', lambda: built)
    assert store_app.data_dir() == tmp_path / 'settings'


def test_the_recognizer_is_its_own_unless_the_settings_name_one_that_is_there(package, tmp_path):
    other = tmp_path / 'other.exe'
    assert transcript.recognizer({'asr_model': 'm'}) == (str(package.own_python), 'm')
    assert transcript.recognizer({'asr_python': str(other), 'asr_model': 'm'})[0] == str(package.own_python)
    other.touch()
    assert transcript.recognizer({'asr_python': str(other), 'asr_model': 'm'})[0] == str(other)


def test_outside_a_package_only_the_settings_say_which_recognizer():
    assert transcript.recognizer({}) == (None, None)


def test_the_setup_fetches_only_a_model_and_names_no_python_in_the_settings(package, capsys):
    assert asr_setup.run('base', 'en', yes=True) == 0
    assert package.steps() == ['fetch', 'worker']
    model = package.data / 'models' / 'faster-whisper-base.en'
    assert settings.load() == {'asr_model': str(model), 'asr_language': 'en'} and asr_setup.model_complete(model)
    said = capsys.readouterr().out
    assert 'PyPI' not in said and 'setup-transcripts.bat' not in said and 'Hugging Face' in said
    assert [path.name for path in package.folder.iterdir()] == [store_app.MANIFEST]            # nothing goes into the package


def test_a_recognizer_that_does_not_load_says_how_to_repair_it_and_downloads_nothing(package, capsys):
    package.installed = False
    assert asr_setup.run('base', 'en', yes=True) == 1
    assert package.steps() == [] and settings.load() == {}
    said = capsys.readouterr().out
    assert 'Repair' in said and 'Press Suggest from audio to try again' in said


def test_the_setup_opens_in_a_console_of_its_own_that_waits_at_the_end(package, monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, 'Popen', lambda command, **options: seen.append((command, options)))
    asr_setup.open_console()
    (command, options), = seen
    assert command[0] == str(package.own_python) and command[-2:] == ['--setup-transcripts', '--pause']
    assert options['cwd'] == package.data and package.data.is_dir()


def test_looking_for_voice_lab_never_makes_the_folder_the_apps_share(package, monkeypatch):
    """Windows would make a private one for the package, and Voice Lab's own would be out of reach from then on."""
    from recorder import handoff

    monkeypatch.delenv('FELS_SUITE_DIR', raising=False)
    local = package.data.parents[3]
    local.mkdir()
    assert not handoff.inbox_exists(package.folder.parent / 'clips')
    assert list(local.iterdir()) == []


def test_a_path_is_shown_as_other_programs_find_it(package, tmp_path):
    (tmp_path / 'settings').mkdir()
    assert store_app.real_path(launch.log_path()) == (tmp_path / 'settings').resolve() / launch.LOG_NAME


class TestWindow:
    @pytest.fixture(autouse=True)
    def qt(self):
        pytest.importorskip('PySide6')

    def test_suggest_from_audio_offers_a_model_and_opens_the_console(self, package, window, session, dialogs, monkeypatch):
        from helpers import record

        opened = []
        monkeypatch.setattr(asr_setup, 'open_console', lambda: opened.append(True))
        record(session, 12.0)
        window.flush()
        dialogs.confirm_answer = True
        window.inspector.clip.suggest.click()
        assert opened == [True] and dialogs.opened == []
        offer = dialogs.confirmations[-1].text
        assert 'Hugging Face' in offer and 'PyPI' not in offer
        assert window.status_text.full_text == transcript.not_set_up() and '.bat' not in transcript.not_set_up()

    def test_check_for_updates_opens_the_store_and_not_the_downloads_on_github(self, package, qapp, monkeypatch):
        from PySide6.QtGui import QDesktopServices

        from recorder.ui import dialogs

        opened, said = [], []
        monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toString()) or True)
        shown = dialogs.Dialogs(None)
        monkeypatch.setattr(shown, 'notice', lambda level, title, text: said.append(text))
        shown.check_for_updates()
        assert opened == [dialogs.STORE_UPDATES_URL] and 'Microsoft Store' in said[0]

    def test_windows_gives_the_window_its_place_on_the_taskbar(self, package, monkeypatch):
        import ctypes

        from recorder import ui

        asked = []
        if not hasattr(ctypes, 'windll'):
            pytest.skip('Windows only')
        monkeypatch.setattr(ctypes.windll.shell32, 'SetCurrentProcessExplicitAppUserModelID', asked.append)
        ui._taskbar_identity()
        assert asked == []


# ---- the package --------------------------------------------------------------------------------------------------------

def package_manifest(name='1.Voice', publisher='CN=A "B" & C', publisher_name='Fel & Co'):
    return ElementTree.fromstring(build_store.manifest(name, publisher, publisher_name))


def find(root, tag):
    return [element for element in root.iter() if element.tag.split('}')[-1] == tag]


def test_the_manifest_carries_the_names_the_store_gave_and_this_version():
    root = package_manifest()
    identity, = find(root, 'Identity')
    assert identity.attrib == {'Name': '1.Voice', 'Publisher': 'CN=A "B" & C', 'ProcessorArchitecture': 'x64',
                               'Version': f'{build_store.base.version()}.0'}            # the fourth number is the Store's own
    assert find(root, 'PublisherDisplayName')[0].text == 'Fel & Co'


def test_the_manifest_names_the_program_the_way_everything_else_does():
    root = package_manifest()
    assert find(root, 'DisplayName')[0].text == settings.APP_NAME == find(root, 'VisualElements')[0].get('DisplayName')
    start = {key.split('}')[-1]: value for key, value in find(root, 'Application')[0].attrib.items()}
    assert start['Executable'] == 'python\\pythonw.exe' and start['Parameters'] == '-E -s -P -m recorder'


def test_the_package_asks_for_the_microphone_and_for_no_more_than_it_needs():
    root = package_manifest()
    assert [element.get('Name') for tag in ('Capability', 'DeviceCapability') for element in find(root, tag)] == [
        'internetClient', 'runFullTrust', 'microphone']


def test_the_languages_of_the_package_are_the_windows_own():
    from recorder.i18n import FOLDER

    languages = [element.get('Language') for element in find(package_manifest(), 'Resource')]
    assert languages == ['en-us', *sorted(path.stem for path in FOLDER.glob('*.json'))]


def test_the_program_file_says_that_its_window_is_sharp():
    own = '<application><windowsSettings><longPathAware>true</longPathAware></windowsSettings></application>'
    marked = build_store.declare_sharp(own)
    settings_in_it, = find(ElementTree.fromstring(marked), 'windowsSettings')
    assert [(element.tag.split('}')[-1], element.text) for element in settings_in_it] == [
        ('longPathAware', 'true'), ('dpiAwareness', 'PerMonitorV2'), ('dpiAware', 'true/pm')]
    assert build_store.declare_sharp(marked) == marked
    with pytest.raises(SystemExit):
        build_store.declare_sharp('<application/>')


def test_codecs_under_the_gpl_are_not_passed_on():
    assert {'python/Lib/site-packages/av', 'python/Lib/site-packages/av.libs'} <= set(build_store.NOT_PASSED_ON)


def test_the_program_is_found_from_the_file_beside_pythons_packages(tmp_path):
    packages = tmp_path / 'app' / 'python' / 'Lib' / 'site-packages'
    packages.mkdir(parents=True)
    assert (packages / build_store.PATH_LINE.strip().replace('\\', '/')).resolve() == (tmp_path / 'app').resolve()
