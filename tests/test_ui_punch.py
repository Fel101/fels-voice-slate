"""Record from here in the window: its button, its key, the countdown, Esc, and its setting."""
import pytest

pytest.importorskip('PySide6')
from PySide6.QtGui import QKeySequence  # noqa: E402

import ui_helpers  # noqa: E402
from helpers import record  # noqa: E402
from recorder import settings  # noqa: E402
from recorder.ui import dialogs as dialog_mod  # noqa: E402


@pytest.fixture
def rolling(window, session, open_fake, clock, player):
    """A 12 s take being recorded again from 6 s, while the seconds before are played."""
    record(session, 12.0)
    window.flush()
    session.punch.now = session.punch.clock
    session.editor.set_playhead(6.0)
    window.actions.punch.trigger()
    open_fake[-1].zero = clock.now
    open_fake[-1].elapsed = open_fake[-1].wall = 0.0
    window._tick()
    window.flush()
    assert session.punch.phase == 'rolling'
    return session.current


def test_the_command_needs_a_take_and_a_microphone(window, session):
    action = window.actions.punch
    window.flush()
    assert not action.isEnabled()
    record(session, 12.0)
    window.flush()
    assert action.isEnabled()
    session.capturing.set_source('system')
    window.flush()
    assert not action.isEnabled()


def test_it_is_in_the_toolbar_and_the_menu_of_the_waveform(window, session):
    record(session, 12.0)
    window.flush()
    assert window.actions.punch in [entry.action for entry in window.editor_panel.toolbar._entries]
    assert window.build_timeline_menu(3.0).actions()[0] is window.actions.punch


def test_it_starts_where_the_playhead_is(window, session, rolling):
    assert session.punch.at == pytest.approx(6.0, abs=0.13)


def test_the_countdown_is_shown_until_the_recording_takes_over(window, session, rolling, clock, player):
    banner = window.editor_panel.live.banner
    assert not banner.isHidden() and '3' in banner.big.text() and 'headphones' in banner.keys.text()
    assert not window.editor_panel.live.wave.live and 'listen' in window.topbar.sub.text()
    player.ended_at = clock.now + 3.0
    clock.advance(3.1)
    window._tick()
    window.flush()
    assert banner.isHidden()
    window._tick()
    assert window.editor_panel.live.wave.live and 'recording' in window.topbar.sub.text()


def test_the_sign_on_top_of_other_programs_does_not_say_it_records_yet(window, session, rolling, monkeypatch):
    monkeypatch.setattr(window, 'isActiveWindow', lambda: False)
    said = []
    monkeypatch.setattr(window.badge, 'show_for', lambda elapsed, key, text=None: said.append(text))
    window._refresh_badge()
    assert 'Listen' in said[-1] and 'F9' in said[-1]


def test_esc_leaves_the_take_as_it_is(window, session, rolling):
    window.actions.escape.trigger()
    window.flush()
    assert not session.capturing.recording and session.workspace.takes == [rolling] and session.current is rolling
    assert session.editor.playhead == 6.0


def test_the_record_key_stops_it_too(window, session, rolling):
    window.actions.record.trigger()
    assert not session.capturing.recording and session.workspace.takes == [rolling]


def test_the_edit_list_calls_the_join_what_it_is(window, session, rolling, clock, player, open_fake):
    player.ended_at = clock.now + 3.0
    clock.advance(3.1)
    window._tick()
    from helpers import RATE, speech
    open_fake[-1]._samples = speech(3.0 + 4.0)
    open_fake[-1].elapsed = 7.0
    session.capturing.stop()
    clock.advance(1.0)
    window._tick()
    window.flush()
    take = session.current
    assert take is not rolling and take.rate == RATE
    middle = take.history.edits[-1]['start_seconds'] + 0.5
    assert any('join' in action.text() for action in window.build_timeline_menu(middle).actions())
    assert window.actions.check_joins.isEnabled()


def test_the_seconds_played_are_a_setting(window, session, dialogs):
    dialogs.settings_answer = {'root': None, 'tail_seconds': 0.5, 'roll_seconds': 5.0, 'ffmpeg': None, 'asr_python': None,
                               'asr_model': None}
    window.open_settings()
    assert dialogs.settings_seen['roll_seconds'] == 3.0 and session.punch.roll_seconds == 5.0
    assert settings.roll_seconds(settings.load(session.settings_file)) == 5.0


def test_settings_shows_and_returns_it(qapp):
    dialog = dialog_mod.SettingsDialog({'roll_seconds': 4.5})
    assert dialog.roll.value() == 4.5 and dialog.values()['roll_seconds'] == 4.5
    dialog.close()


def test_its_key_moves_when_the_record_key_is_the_same(window, session, dialogs):
    assert window.actions.punch.shortcut() == QKeySequence('Ctrl+P')
    settings.update({'record_key': 'Ctrl+P'}, session.settings_file)
    window._apply_record_key()
    assert window.actions.record.shortcut() == QKeySequence('Ctrl+P')
    assert window.actions.punch.shortcut() == QKeySequence('Ctrl+Shift+P') and 'Ctrl+Shift+P' in window.actions.punch.toolTip()


def test_the_view_draws_while_it_waits_and_while_it_records(window, session, rolling, qapp, clock, player):
    window.resize(1440, 900)
    window.show()
    window._tick()
    ui_helpers.pump(qapp, 4)
    assert not window.editor_panel.live.wave.grab().isNull()
