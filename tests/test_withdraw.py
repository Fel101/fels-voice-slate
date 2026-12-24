"""Withdrawing the permission for a clip, several clips or a whole speaker: what stops, what is said, and what stays."""
import datetime as dt
import json
import os
from pathlib import Path

import pytest

from helpers import fill, finish_batch, record
from recorder import manifest
from recorder.session.workspace import kept_total


def keep(session, label=''):
    take = record(session, 12.0)
    fill(session)
    session.workspace.set_meta(label=label, adult_use_confirmed=True, speaker_adult_confirmed=True)
    session.keep()
    return take


def said(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def texts(menu):
    return [action.text() for action in menu.actions() if action.text()]


# ---- in the session ---------------------------------------------------------------------------------------------------

def test_withdrawing_covers_every_clip_given_and_says_when(session):
    first, second, third = [keep(session) for _ in range(3)]
    audio = first.export_path.read_bytes()
    session.batch.withdraw([first, second])
    finish_batch(session)
    for take in (first, second):
        data = said(take.sidecar_path)
        assert data['consent_confirmed'] is False and 'adult_use_confirmed' not in data and take.withdrawn
        assert dt.datetime.fromisoformat(data['consent_withdrawn_at']).tzinfo is not None
        assert take.meta['consent_confirmed'] is False
    assert not third.withdrawn and first.export_path.read_bytes() == audio
    assert len(manifest.collect(session.lib)[0]) == 1
    assert 'withdrawn' in session.status_text and '2' in session.status_text


def test_unticking_the_box_is_the_same_thing(session):
    take = keep(session)
    session.workspace.set_meta(consent_confirmed=False)
    assert take.withdrawn and 'consent_withdrawn_at' in said(take.sidecar_path)


def test_it_lasts_and_the_permission_can_be_given_again(session, make_session):
    keep(session)
    session.batch.withdraw(list(session.workspace.takes))
    finish_batch(session)
    session.close()
    again = make_session(session.lib.root)
    [back] = again.workspace.takes
    assert back.withdrawn and not back.changed
    again.workspace.open_take(back)
    again.workspace.set_meta(consent_confirmed=True)
    assert back.withdrawn and back.changed                      # Keep writes it, as ever
    again.keep()
    assert not back.withdrawn and 'consent_withdrawn_at' not in said(back.sidecar_path)


def test_a_take_not_kept_loses_its_ticks_and_nothing_else(session):
    take = record(session, 12.0)
    fill(session)
    session.batch.withdraw([take])
    finish_batch(session)
    assert take.meta['consent_confirmed'] is False and not take.withdrawn and take.meta['origin'] == 'recorded in my room'


def test_a_whole_speaker_includes_clips_the_list_could_not_load(session, make_session):
    """A clip whose original has gone is not in the list, but a manifest still has it."""
    keep(session)
    lost = keep(session)
    session.close()
    lost.master_path.unlink()
    again = make_session(session.lib.root)
    assert len(again.workspace.takes) == 1 and len(manifest.collect(again.lib)[0]) == 2
    again.batch.withdraw_speaker()
    finish_batch(again)
    assert said(lost.sidecar_path)['consent_confirmed'] is False and manifest.collect(again.lib)[0] == []


def test_another_speakers_clips_are_left_alone(session):
    mine = keep(session)
    session.workspace.add_speaker('Other Speaker')
    theirs = keep(session)
    session.batch.withdraw_speaker()
    finish_batch(session)
    assert theirs.withdrawn and not mine.withdrawn and said(mine.sidecar_path)['consent_confirmed'] is True


def test_a_clip_that_cannot_be_written_is_named_and_tried_again(session, monkeypatch, clock):
    good, held = keep(session, 'The good one'), keep(session, 'The held one')
    real = os.replace

    def replace(source, target):
        if Path(target) == Path(held.sidecar_path):
            raise PermissionError('the file is in use')
        return real(source, target)

    monkeypatch.setattr(os, 'replace', replace)
    session.batch.withdraw([good, held])
    finish_batch(session)
    assert good.withdrawn and held.withdrawn                     # the person has said so, whatever the disk says
    assert said(held.sidecar_path)['consent_confirmed'] is True
    assert 'The held one' in session.bus.notices[-1].text and 'in use' in session.bus.notices[-1].text
    monkeypatch.setattr(os, 'replace', real)
    clock.advance(60)
    session.tick()
    assert said(held.sidecar_path)['consent_confirmed'] is False and held.withdrawn


def test_the_totals_count_what_may_be_used(session):
    first, second = keep(session), keep(session)
    session.batch.withdraw([first])
    finish_batch(session)
    assert kept_total(session.workspace.takes) == (1, second.kept_seconds)


# ---- in the window ----------------------------------------------------------------------------------------------------

@pytest.fixture
def withdrawn(window, session):
    take = keep(session)
    session.batch.withdraw([take])
    finish_batch(session)
    window.flush()
    return take


def test_the_list_says_no_permission(window, withdrawn):
    [row] = window.library.rows()
    assert row.status == 'No permission' and 'taken back' in row.tip and 'Drag' not in row.tip


def test_a_withdrawn_clip_is_not_copied_dragged_or_sent(window, session, dialogs, withdrawn):
    assert not window.actions.save_copy.isEnabled() and not window.actions.lab_handoff.isEnabled()
    assert window.library.make_drag([withdrawn]) is None
    window.save_copy()
    assert not dialogs.asked and 'permission' in session.status_text
    menu = window.build_take_menu(withdrawn)
    named = {action.text(): action for action in menu.actions()}
    assert not named['Save a copy...'].isEnabled() and 'Withdraw permission...' not in named


def test_dragging_a_mixed_selection_takes_only_the_clips_that_may_be_used(window, session, withdrawn):
    fine = keep(session)
    window.flush()
    urls = window.library.make_drag([withdrawn, fine]).mimeData().urls()
    assert [Path(url.toLocalFile()) for url in urls] == [fine.export_path]


def test_dragging_only_a_withdrawn_clip_says_why_nothing_happens(window, session, withdrawn):
    window.library.run_drag = lambda drag, actions: pytest.fail('it was dragged out')
    window.library._drag([withdrawn])
    assert 'permission' in session.status_text


def test_the_menu_withdraws_one_clip_after_a_question(window, session, dialogs):
    take = keep(session)
    window.flush()
    assert 'Withdraw permission...' in texts(window.build_take_menu(take))
    dialogs.confirm_answer = False
    window.withdraw([take])
    assert not session.batch.running and not take.withdrawn
    dialogs.confirm_answer = True
    window.withdraw([take])
    finish_batch(session)
    assert take.withdrawn


def test_the_menu_of_several_clips_withdraws_them_all(window, session):
    takes = [keep(session), keep(session)]
    window.flush()
    assert 'Withdraw permission for 2 clips...' in texts(window.build_selection_menu(takes))


def test_the_speaker_menu_withdraws_everything_they_kept(window, session, dialogs):
    takes = [keep(session), keep(session)]
    window.flush()
    assert window.actions.withdraw_speaker in window.build_speaker_menu().actions()
    assert window.actions.withdraw_speaker.isEnabled()
    dialogs.confirm_answer = True
    window.withdraw_speaker()
    finish_batch(session)
    window.flush()
    assert all(take.withdrawn for take in takes) and not window.actions.withdraw_speaker.isEnabled()


def test_a_speaker_with_nothing_kept_has_nothing_to_withdraw(window, session):
    record(session, 12.0)
    window.flush()
    assert not window.actions.withdraw_speaker.isEnabled()


def test_the_list_can_show_only_the_clips_without_permission(window, session, withdrawn):
    keep(session)
    window.flush()
    window.library.show_takes('withdrawn')
    assert [row.take for row in window.library.rows()] == [withdrawn]


def test_a_script_line_needs_another_clip_once_its_own_is_withdrawn(session):
    session.script.lines = ['The harbour lights came on at dusk.']
    take = record(session, 12.0, script_line='The harbour lights came on at dusk.')
    fill(session)
    session.keep()
    assert [line.kept for line in session.script.progress([take])] == [1]
    session.workspace.withdraw(take)
    assert [line.kept for line in session.script.progress([take])] == [0]
