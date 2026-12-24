"""Taking a statement back on a kept clip: the permission, or either of the two 18+ statements. It reaches the clip's sidecar at
once, so it lasts, and everything that reads the sidecar (Voice Lab, the manifest, a dataset) goes by it."""
import json
import os
from pathlib import Path

import pytest

from helpers import fill, record
from recorder import handoff, manifest
from recorder.store import ADULT_STATEMENTS

STATEMENTS = ('consent_confirmed', *ADULT_STATEMENTS)


@pytest.fixture
def kept(session):
    """A kept clip with all three statements."""
    take = record(session, 12.0)
    fill(session)
    session.workspace.set_meta(adult_use_confirmed=True, speaker_adult_confirmed=True)
    session.keep()
    return take


def said(take):
    return json.loads(Path(take.sidecar_path).read_text(encoding='utf-8'))


def reopened(session, make_session):
    assert session.close() == []
    [back] = make_session(session.lib.root).workspace.takes
    return back


@pytest.fixture
def locked(monkeypatch):
    """Another program has the sidecar open, so it cannot be replaced, until `locked.clear()`."""
    held, real = {'yes'}, os.replace

    def replace(source, target):
        if held and str(target).endswith('.json') and 'autosave' not in str(target) and Path(target).parent.name != 'clips':
            raise PermissionError('the file is in use')
        return real(source, target)

    monkeypatch.setattr(os, 'replace', replace)
    return held


def test_an_18_statement_taken_back_leaves_the_sidecar_at_once(session, kept):
    audio, before = kept.export_path.read_bytes(), said(kept)
    session.workspace.set_meta(adult_use_confirmed=False)
    after = said(kept)
    assert 'adult_use_confirmed' not in after and after['speaker_adult_confirmed'] is True
    before.pop('adult_use_confirmed')
    assert after == before and kept.export_path.read_bytes() == audio       # nothing else changed, and not the clip
    assert not kept.changed and 'already sent' in session.status_text


def test_the_permission_taken_back_takes_the_18_statements_with_it(session, kept):
    audio = kept.export_path.read_bytes()
    session.workspace.set_meta(consent_confirmed=False)
    data = said(kept)
    assert data['consent_confirmed'] is False and not set(ADULT_STATEMENTS) & set(data)
    assert 'consent_confirmed_at' not in data and kept.export_path.read_bytes() == audio
    assert not kept.changed and 'taken back' in session.status_text


@pytest.mark.parametrize('key', STATEMENTS)
def test_what_was_taken_back_stays_so_after_a_restart(session, make_session, kept, key):
    session.workspace.set_meta(**{key: False})
    back = reopened(session, make_session)
    assert back.kept and back.meta[key] is False


def test_voice_lab_gets_what_still_stands(session, kept):
    session.workspace.set_meta(adult_use_confirmed=False)
    _, sidecar = handoff.Clip.from_take(kept).read()
    assert 'adult_use_confirmed' not in json.loads(sidecar)
    session.workspace.set_meta(consent_confirmed=False)
    with pytest.raises(handoff.HandoffError, match='no confirmed permission'):
        handoff.Clip.from_take(kept).check()


def test_a_clip_without_permission_is_left_out_of_what_is_exported(session, kept):
    assert len(manifest.collect(session.lib)[0]) == 1 and manifest.tally(session.lib)[0] == 1
    session.workspace.set_meta(consent_confirmed=False)
    rows, left_out = manifest.collect(session.lib)
    assert rows == [] and 'permission' in left_out[0][1] and manifest.tally(session.lib)[0] == 0


def test_given_again_it_counts_once_the_clip_is_updated(session, make_session, kept):
    session.workspace.set_meta(consent_confirmed=False)
    session.workspace.set_meta(consent_confirmed=True)
    assert kept.changed and said(kept)['consent_confirmed'] is False        # a tick is only written by Keep, as ever
    session.keep()
    data = said(kept)
    assert data['consent_confirmed'] is True and data['consent_confirmed_at'] == kept.meta['consent_confirmed_at']
    assert not kept.changed and not set(ADULT_STATEMENTS) & set(data)
    assert reopened(session, make_session).meta['consent_confirmed'] is True


def test_new_words_not_kept_yet_leave_the_kept_clip_and_its_permission(session, make_session, kept):
    """The tick goes for the new words, but what was kept was permitted for the words it has."""
    session.workspace.set_meta(origin='somewhere else')
    assert kept.meta['consent_confirmed'] is False
    data = said(kept)
    assert [data[key] for key in STATEMENTS] == [True, True, True] and data['origin'] == 'recorded in my room'


def test_a_take_not_kept_has_nothing_to_take_back(session):
    take = record(session, 12.0)
    fill(session)
    session.workspace.set_meta(consent_confirmed=False)
    assert not take.taken_back and 'taken back' not in session.status_text


def test_going_back_to_the_kept_clip_does_not_bring_it_back(session, kept):
    session.workspace.set_meta(adult_use_confirmed=False, notes='a note')
    session.workspace.revert()
    assert session.current.meta['adult_use_confirmed'] is False and session.current.meta['notes'] == ''


def test_a_sidecar_that_is_in_use_is_tried_again(session, make_session, kept, locked, clock):
    session.workspace.set_meta(consent_confirmed=False)
    assert said(kept)['consent_confirmed'] is True and 'not saved' in session.status_text
    assert kept.taken_back and not session.workspace.settle_taken_back([kept])
    locked.clear()
    clock.advance(30)
    session.tick()
    assert said(kept)['consent_confirmed'] is False and not kept.taken_back
    assert session.workspace.settle_taken_back([kept])


def test_going_back_while_the_sidecar_is_in_use_is_refused(session, kept, locked):
    session.workspace.set_meta(adult_use_confirmed=False)
    with pytest.raises(OSError):
        session.workspace.revert()
    assert kept.meta['adult_use_confirmed'] is False


def test_ticked_again_before_it_could_be_saved_it_still_needs_keep(session, kept, locked, clock):
    session.workspace.set_meta(adult_use_confirmed=False)
    session.workspace.set_meta(adult_use_confirmed=True)
    locked.clear()
    clock.advance(30)
    session.tick()
    assert 'adult_use_confirmed' not in said(kept) and kept.changed


def test_the_label_still_reaches_the_sidecar_by_itself(session, kept, clock):
    session.workspace.set_meta(label='A name')
    clock.advance(30)
    session.tick()
    data = said(kept)
    assert data['label'] == 'A name' and [data[key] for key in STATEMENTS] == [True, True, True]


@pytest.mark.parametrize('command', ['lab_handoff', 'export_manifest', 'export_dataset'])
def test_nothing_is_sent_or_exported_while_it_is_not_saved(window, session, dialogs, kept, locked, command):
    """The old statement is still in the sidecar, and that is what would go."""
    session.workspace.set_meta(adult_use_confirmed=False)
    window.flush()
    getattr(window, command)()
    assert not session.batch.running and 'took back' in session.bus.notices[-1].text


def test_the_boxes_in_the_window_take_it_back(window, session, kept):
    window.flush()
    window.inspector.ready.statements['speaker_adult_confirmed'].setChecked(False)
    assert 'speaker_adult_confirmed' not in said(kept) and said(kept)['consent_confirmed'] is True
    window.inspector.ready.consent.setChecked(False)
    window.flush()
    assert said(kept)['consent_confirmed'] is False
    assert not window.inspector.ready.statements['adult_use_confirmed'].isChecked()


def test_opening_another_take_takes_nothing_back(window, session, kept):
    """The boxes are cleared for the take that opens, which is not the person clearing them."""
    window.flush()
    record(session, 12.0)
    window.flush()
    session.workspace.open_take(kept)
    window.flush()
    assert [said(kept)[key] for key in STATEMENTS] == [True, True, True]
