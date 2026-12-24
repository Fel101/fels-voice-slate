"""Record from here (punch and roll): the seconds before the playhead are played, the recording takes over, and a new take is
made of the old one up to there and what was recorded. The take before it is never changed."""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from helpers import RATE, fill, finish_batch, record, speech, tone
from recorder import audio_core as ac
from recorder import audio_io, settings
from recorder import capture as cap
from recorder.core import punch as core
from recorder.core.edits import describe
from recorder.session.punch import punch_key

ROLL = 3.0


@pytest.fixture
def old(session):
    """A 12 s take with a script line, its statements and a cut near its start; its first 6 s are to be kept."""
    take = record(session, samples=speech(12.0), script_line='The harbour lights came on at dusk.')
    fill(session, consent=False)
    session.editor.set_selection(1.0, 2.0)
    session.editor.cut_selection()
    session.editor.clear_selection()
    session.workspace.set_meta(label='Chapter one', notes='take care of the name')
    session.punch.now = session.punch.clock
    return take


class Reading:
    """Drives a punch: what the microphone hears and when, and when the last sound before it is heard."""

    def __init__(self, session, clock, player, fakes):
        self.session, self.clock, self.player, self.fakes = session, clock, player, fakes

    def begin(self, at=6.0):
        assert self.session.punch.start(at) is True, self.session.bus.notices[-1].text
        self.fake = self.fakes[-1]
        self.fake.elapsed = self.fake.wall = 0.0
        self.session.tick()
        assert self.session.punch.phase == 'opening'            # nothing is played before the microphone sends sound
        self.fake.zero = self.clock.now
        self.session.tick()
        assert self.session.punch.phase == 'rolling'
        return self

    def take_over(self, late=0.0):
        """The roll has been played, and its end is heard `late` seconds after it should be."""
        self.moment = ROLL + late
        self.player.ended_at = self.clock.now + self.moment
        self.clock.advance(self.moment + 0.05)
        self.session.tick()
        assert self.session.punch.phase == 'recording'
        return self

    def finish(self, new, before=None):
        """Stop, having recorded `new` from the moment it took over, and `before` (quiet) until then."""
        start = int(round(self.moment * RATE))
        self.fake._samples = np.concatenate([np.zeros(start, np.float32) if before is None else before, new])
        self.fake.elapsed = self.fake.wall = len(self.fake._samples) / RATE
        self.session.capturing.stop()
        self.clock.advance(1.0)
        self.session.tick()
        return self.session.current


@pytest.fixture
def reading(session, clock, player, open_fake):
    return Reading(session, clock, player, open_fake)


def heard(session, take):
    """The clip as it sounds."""
    return session.lib.process_native(take)


# ---- the parts --------------------------------------------------------------------------------------------------------

def test_edits_before_the_point_stay_and_the_others_go():
    edits = [{'op': 'cut', 'start_seconds': 1.0, 'end_seconds': 2.0}, {'op': 'gain', 'gain_db': 3.0, 'start_seconds': 5.0,
             'end_seconds': 9.0}, {'op': 'fade', 'direction': 'out', 'start_seconds': 5.5, 'end_seconds': 9.0},
             {'op': 'silence', 'start_seconds': 5.99, 'end_seconds': 7.0}, {'op': 'cut', 'start_seconds': 8.0, 'end_seconds': 9.0}]
    kept = core.edits_before(edits, 6.0)
    assert [(e['op'], e['start_seconds'], e['end_seconds']) for e in kept] == [('cut', 1.0, 2.0), ('gain', 5.0, 6.0)]
    assert edits[1]['end_seconds'] == 9.0                       # the take's own recipe is not touched


@pytest.mark.parametrize('before, after, shape', [((10,), (5,), (15,)), ((10, 2), (5,), (15, 2)), ((10,), (5, 2), (15, 2)),
                                                  ((10, 1), (5, 2), (15, 2)), ((10, 2), (5, 2), (15, 2))])
def test_mono_and_stereo_are_put_together_without_changing_either(before, after, shape):
    x, y = np.full(before, 0.25, np.float32), np.full(after, -0.5, np.float32)
    whole = core.put_together(x, y)
    assert whole.shape == shape and (whole[:10] == 0.25).all() and (whole[10:] == -0.5).all()


def test_the_roll_is_the_last_seconds_and_begins_and_ends_without_a_click():
    x = np.ones(10 * RATE, np.float32)
    roll = core.roll_of(x, RATE, 3.0)
    assert len(roll) == 3 * RATE and roll[0] == 0.0 and roll[-1] < 0.01 and roll[RATE] == 1.0 and x[-1] == 1.0
    assert len(core.roll_of(x[:RATE], RATE, 3.0)) == RATE


# ---- a take recorded again from a point in it --------------------------------------------------------------------------

def test_the_new_take_is_the_old_one_up_to_the_point_and_then_the_new_recording(session, old, reading):
    samples, original = old.samples.copy(), old.master_path.read_bytes()
    new = tone(4.0, freq=330.0)
    take = reading.begin().take_over().finish(new)
    at = take.meta['punched_from']['at_seconds']
    assert take is not old and take is session.workspace.takes[0] and at == pytest.approx(6.0, abs=0.13)
    first = len(take.samples) - len(new) - int(core.LEAD_SECONDS * RATE)
    assert first / RATE == pytest.approx(at, abs=0.001) and np.array_equal(take.samples[:first], samples[:first])
    assert np.array_equal(take.samples[-len(new):], new)
    assert len(heard(session, take)) / RATE == pytest.approx(at - 1.0 + 4.0, abs=0.03)       # less the cut at its start
    assert take.master_path.is_file() and take.master_path != old.master_path
    assert old.master_path.read_bytes() == original and np.array_equal(old.samples, samples)
    assert [e['op'] for e in old.history.edits] == ['cut'] and old in session.workspace.takes


def test_what_is_heard_is_the_seconds_before_the_point_with_the_cuts_made(session, old, reading, player):
    reading.begin(at=3.0)
    assert ('load', pytest.approx(2.0 * RATE, abs=0.2 * RATE), RATE) == player.log[-2] and player.log[-1][0] == 'play'


def test_the_join_is_a_cut_that_hides_what_came_before_it_took_over(session, old, reading):
    quiet = np.full(int(ROLL * RATE), 0.5, np.float32)
    take = reading.begin().take_over().finish(tone(4.0, amp=0.1), before=quiet)
    join = take.history.edits[-1]
    at = take.meta['punched_from']['at_seconds']
    assert join['punch'] is True and join['op'] == 'cut' and join['start_seconds'] == pytest.approx(at, abs=0.001)
    assert join['end_seconds'] - join['start_seconds'] == pytest.approx(core.LEAD_SECONDS, abs=0.001)
    assert np.abs(heard(session, take)).max() < 0.3             # none of the loud part is heard
    assert 'join' in describe(join) and session.transport.check_cuts()


def test_an_output_heard_late_moves_the_place_it_takes_over(session, old, reading):
    """The recording takes over when the last sound was heard, not when it was handed to the sound card."""
    take = reading.begin().take_over(late=0.2).finish(tone(4.0, freq=330.0))
    assert np.array_equal(take.samples[-4 * RATE:], tone(4.0, freq=330.0)) and len(heard(session, take)) == pytest.approx(
        (take.meta['punched_from']['at_seconds'] - 1.0 + 4.0) * RATE, abs=0.03 * RATE)


def test_the_text_and_processing_come_along_and_no_tick_does(session, old, reading):
    session.workspace.set_meta(consent_confirmed=True, adult_use_confirmed=True, speaker_adult_confirmed=True)
    session.editor.set_chain('level', 'Gain', gain_db=4.0)
    take = reading.begin().take_over().finish(tone(4.0))
    meta = take.meta
    assert (meta['label'], meta['notes'], meta['origin']) == ('Chapter one', 'take care of the name', 'recorded in my room')
    assert meta['transcript'] == old.meta['transcript'] and meta['script_line'] == old.meta['script_line']
    assert not any(meta[key] for key in ('consent_confirmed', 'adult_use_confirmed', 'speaker_adult_confirmed'))
    assert take.needs_transcript_review and take.history.chain['level']['gain_db'] == 4.0
    assert old.meta['consent_confirmed'] is True and 'punched' in take.flags and take.purpose is old.purpose


def test_the_recognizers_guess_at_the_old_reading_is_not_the_text_of_the_new_one(session, old, reading):
    session.workspace.set_meta(transcript='a guess')
    old.meta['draft_text'] = 'a guess'
    assert reading.begin().take_over().finish(tone(4.0)).meta['transcript'] == ''


def test_markers_stay_where_the_sound_they_mark_is(session, old, reading):
    old.meta['markers'] = [0.5, 9.0]
    reading.begin().take_over()
    reading.fake.elapsed = ROLL + 1.5                           # a second and a half into what is new
    session.capturing.add_marker()
    take = reading.finish(tone(4.0))
    at = take.meta['punched_from']['at_seconds']
    assert take.meta['markers'] == [0.5, pytest.approx(at + core.LEAD_SECONDS + 1.5, abs=0.002)]


def test_it_can_be_kept_and_comes_back_after_a_restart(session, old, reading, make_session):
    take = reading.begin().take_over().finish(tone(4.0))
    before = heard(session, take)
    fill(session)
    take.transcript_checked()
    session.keep()
    data = json.loads(Path(take.sidecar_path).read_text(encoding='utf-8'))
    assert data['punched_from'] == take.meta['punched_from'] and data['edits'][-1]['punch'] is True and 'punched' in data['flags']
    assert session.close() == []
    again = make_session(session.lib.root)
    back = next(t for t in again.workspace.takes if t.id == take.id)
    assert back.kept and not back.changed and back.meta['punched_from'] == take.meta['punched_from']
    after = heard(again, back)
    # from 2 s on, where the join is: the cut at 1 s is on a sample that is exactly 0, which 24 bits can put on either side
    assert len(after) == len(before) and np.abs(after - before)[2 * RATE:].max() < 1e-5


def test_one_that_is_not_kept_has_its_join_after_a_crash(session, old, reading, make_session):
    """The recipe is saved with the original, not some seconds later: without it what the join hides would be heard."""
    take = reading.begin().take_over().finish(tone(4.0))
    again = make_session(session.lib.root)                      # the first session never closes
    back = next(t for t in again.workspace.takes if t.master_path == take.master_path)
    assert back.history.edits == take.history.edits and back.meta['punched_from'] == take.meta['punched_from']


def test_one_that_could_not_be_written_at_stop_has_its_join_once_it_is(session, old, reading, make_session, monkeypatch):
    """A full disk at Stop keeps the take in memory. Closing writes its original, and the recipe has to come with it."""
    def full(*args, **kwargs):
        raise OSError('the disk is full')

    reading.begin().take_over()
    with monkeypatch.context() as disk:
        disk.setattr(session.lib, 'save_master', full)
        take = reading.finish(tone(4.0))
        assert take.unsaved and take.history.edits[-1]['punch'] is True
    assert session.close() == []
    back = next(t for t in make_session(session.lib.root).workspace.takes if t.master_path == take.master_path)
    assert back.history.edits == take.history.edits and back.meta['punched_from'] == take.meta['punched_from']


def test_a_part_of_it_has_its_join_after_a_crash(session, old, reading, make_session):
    take = reading.begin().take_over().finish(tone(6.0, amp=0.1))
    session.batch.split(take, [(0, 5 * RATE), (5 * RATE, len(take.samples))])
    finish_batch(session)
    part = next(t for t in session.workspace.takes if (t.meta.get('split_from') or {}).get('start_seconds') == 5.0)
    back = next(t for t in make_session(session.lib.root).workspace.takes if t.master_path == part.master_path)
    assert part.history.edits[-1]['punch'] is True and back.history.edits == part.history.edits


def test_undo_does_not_bring_back_what_the_join_hides(session, old, reading):
    take = reading.begin().take_over().finish(tone(4.0))
    edits = list(take.history.edits)
    assert not take.history.can_undo
    session.editor.set_selection(3.0, 3.5)
    session.editor.cut_selection()
    session.editor.undo()
    assert take.history.edits == edits


def test_an_imported_stereo_take_goes_on_with_a_mono_microphone(session, clock, player, open_fake):
    left = speech(12.0)
    old = session.workspace.add_take(np.column_stack([left, left * 0.5]), RATE, 'import', {'file': 'reading.wav'})
    session.punch.now = session.punch.clock
    take = Reading(session, clock, player, open_fake).begin().take_over().finish(tone(4.0))
    assert take.channels == 2 and (take.source, old.source) == ('mic', 'import')
    assert np.array_equal(take.samples[-4 * RATE:, 0], take.samples[-4 * RATE:, 1])


def test_again_and_again(session, old, reading):
    """A slip after the first one is put right: each time the take before it is what is recorded on from."""
    first = reading.begin(6.0).take_over().finish(tone(4.0, freq=330.0))
    join = first.history.edits[-1]['end_seconds']
    second = reading.begin(join + 2.0).take_over().finish(tone(3.0, freq=440.0))
    assert len([e for e in second.history.edits if e.get('punch')]) == 2 and second.meta['punched_from']['take'] == first.id
    seconds = first.meta['punched_from']['at_seconds'] - 1.0 + 2.0 + 3.0
    assert len(heard(session, second)) / RATE == pytest.approx(seconds, abs=0.2)
    assert len(session.workspace.takes) == 3


def test_it_can_go_on_from_the_end_of_a_take(session, old, reading):
    take = reading.begin(12.0).take_over().finish(tone(4.0))
    assert len(heard(session, take)) / RATE == pytest.approx(11.0 + 4.0, abs=0.15)


def test_a_kept_clip_stays_as_it_was_kept(session, old, reading):
    session.workspace.set_meta(consent_confirmed=True)
    old.transcript_checked()
    session.keep()
    files = {path: path.read_bytes() for path in (old.export_path, old.sidecar_path, old.master_path)}
    take = reading.begin().take_over().finish(tone(4.0))
    assert not take.kept and old.kept and not old.changed
    assert all(path.read_bytes() == data for path, data in files.items())


def test_a_part_of_it_does_not_bring_back_what_the_join_hides(session, old, reading):
    """A part of a split take starts from the original."""
    loud = np.full(int(ROLL * RATE), 0.9, np.float32)
    take = reading.begin().take_over().finish(tone(6.0, amp=0.1), before=loud)
    session.batch.split(take, [(0, 5 * RATE), (5 * RATE, len(take.samples))])
    finish_batch(session)
    part = next(t for t in session.workspace.takes if (t.meta.get('split_from') or {}).get('start_seconds') == 5.0)
    assert np.abs(part.samples).max() > 0.8 and np.abs(heard(session, part)).max() < 0.3


def test_the_playhead_is_left_before_the_join(session, old, reading):
    take = reading.begin().take_over().finish(tone(4.0))
    at = take.meta['punched_from']['at_seconds']
    assert session.editor.playhead == pytest.approx(at - 2.0, abs=0.02)
    assert 'new take' in session.status_text and f'{at - 1.0:.1f} s' in session.status_text


# ---- stopping before it takes over -------------------------------------------------------------------------------------

def test_stop_before_it_takes_over_changes_nothing(session, old, reading, player, recycle):
    reading.begin()
    session.capturing.stop()
    assert not session.capturing.recording and not session.punch.active and session.workspace.takes == [old]
    assert player.log[-1] == ('stop',) and 'as it was' in session.status_text and session.current is old
    assert not list((session.lib.folder(session.slug) / 'masters').glob('*.part*')) and session.bus.notices == []


def test_the_input_stays_armed_when_it_was(session, old, reading):
    session.capturing.toggle_arm()
    reading.begin()
    session.capturing.stop()
    assert session.capturing.armed


def test_a_microphone_that_goes_before_it_takes_over_changes_nothing(session, old, reading):
    reading.begin().fake._alive = False
    session.tick()
    assert session.workspace.takes == [old] and 'microphone stopped' in session.status_text and not session.punch.active


def test_a_microphone_that_goes_after_it_keeps_what_was_said(session, old, reading, clock):
    reading.begin().take_over()
    reading.fake._samples = np.concatenate([np.zeros(int(ROLL * RATE), np.float32), tone(2.0)])
    reading.fake._alive = False
    session.tick()
    take = session.current
    assert take is not old and 'interrupted' in take.flags and take.history.edits[-1]['punch'] is True


def test_an_output_that_stops_does_not_leave_the_microphone_open(session, old, reading, clock):
    reading.begin()
    clock.advance(ROLL + 4.0)
    session.tick()
    assert not session.capturing.recording and 'sound stopped' in session.status_text and session.workspace.takes == [old]


def test_an_output_that_will_not_play_says_so(session, old, clock, player, open_fake, monkeypatch):
    def broken(start=0.0, loop=None):
        raise OSError('no output device')

    monkeypatch.setattr(player, 'play', broken)
    session.punch.start(6.0)
    open_fake[-1].zero = clock.now
    session.tick()
    assert 'no output device' in session.bus.notices[-1].text and not session.capturing.recording
    assert session.workspace.takes == [old]


def test_sound_that_comes_out_somewhere_else_is_said(session, old, reading, player):
    """Through the speakers instead of the headphones that were chosen, the microphone would hear it."""
    player.fallback = 'the headphones are not there'
    reading.begin()
    assert "Windows' default" in session.status_text


def test_closing_while_it_waits_leaves_no_take(session, old, reading):
    reading.begin()
    assert session.close() == [] and session.workspace.takes == [old]


# ---- when it cannot be done ----------------------------------------------------------------------------------------------

def test_with_nothing_before_the_playhead_it_says_where_to_put_it(session, old, open_fake):
    session.editor.set_playhead(0.0)
    assert session.punch.start() is False
    assert 'just before the mistake' in session.bus.notices[-1].text and not open_fake


def test_it_is_for_a_microphone(session, old, open_fake):
    session.capturing.set_source('system')
    assert session.punch.start(6.0) is False and 'Microphone' in session.bus.notices[-1].text and not open_fake


def test_a_microphone_at_another_rate_cannot_go_on_from_the_take(session, old, monkeypatch):
    from helpers import FakeCapture
    fake = FakeCapture(rate=44100, kind='mic')
    fake.recording = fake.armed = False
    monkeypatch.setattr(cap, 'open_capture', lambda *a, **k: fake)
    assert session.punch.start(6.0) is False
    assert '44.1 kHz' in session.bus.notices[-1].text and '48 kHz' in session.bus.notices[-1].text
    assert fake.closed and not session.punch.active and session.capturing.state == 'idle'


def test_a_take_as_long_as_its_purpose_allows_has_no_room(session, open_fake):
    session.workspace.set_purpose('sentence')
    record(session, 60.0)
    assert session.punch.start(59.8) is False and 'no room' in session.bus.notices[-1].text


def test_the_whole_reading_stops_at_the_longest_recording_of_the_takes_own_purpose(session, open_fake, clock, player):
    session.workspace.set_purpose('sentence')
    take = record(session, 50.0)
    session.workspace.set_purpose('audition')                  # what new takes are for has changed since
    session.punch.now = session.punch.clock
    reading = Reading(session, clock, player, open_fake).begin(49.0).take_over()
    reading.fake._samples = np.zeros(int((ROLL + 11.5) * RATE), np.float32)
    reading.fake.elapsed = reading.fake.wall = ROLL + 11.5
    session.tick()
    assert not session.capturing.recording and session.capturing.ended_by == 'limit' and session.current.purpose is take.purpose


def test_hands_free_reading_leaves_it_alone(session, old, reading, clock):
    session.script.load_text('The harbour lights came on at dusk.\nAnother line.') if hasattr(session.script, 'load_text') \
        else setattr(session.script, 'lines', ['The harbour lights came on at dusk.', 'Another line.'])
    session.run.set_options(next_line=True, stop_after_pause=True)
    reading.begin().take_over()
    reading.fake.loudness = lambda: np.array([[1.0, -20.0], [2.0, -20.0], [20.0, -90.0]])
    session.tick()
    assert session.capturing.recording and not session.capturing.finishing


# ---- while it runs ---------------------------------------------------------------------------------------------------------

def test_the_clock_goes_on_from_the_take(session, old, reading, player):
    reading.begin()
    player.pos = 1.0
    session.tick()
    assert session.punch.seconds_left == 2 and session.capturing.elapsed == pytest.approx(5.0 - 2.0, abs=0.15)
    reading.take_over()
    reading.fake.elapsed = reading.fake.wall = ROLL + 2.0
    session.tick()
    assert session.punch.seconds_left is None and session.capturing.elapsed == pytest.approx(5.0 + 2.0, abs=0.15)
    rows = session.capturing.envelope()
    assert rows[0, 0] < 0.1 and (np.diff(rows[:, 0]) >= 0).all()


def test_the_roll_is_a_setting_kept_in_its_range(session, make_session):
    session.punch.set_roll(5)
    assert make_session(session.lib.root).punch.roll_seconds == 5.0
    assert [settings.roll_seconds({'roll_seconds': v}) for v in (0, 99, 'x', None, True)] == [1.0, 10.0, 3.0, 3.0, 1.0]


def test_its_key_moves_out_of_the_way_of_the_record_key():
    assert punch_key('F9') == 'Ctrl+P' and punch_key('ctrl+p') == 'Ctrl+Shift+P'


# ---- the clocks of the sound card --------------------------------------------------------------------------------------------

def test_where_a_moment_fell_in_the_recording_goes_by_when_sound_was_captured():
    backend = SimpleNamespace(kind='mic', rate=RATE, channels=1, open=lambda on_block: None, close=lambda: None)
    capture = cap.Capture(backend, 0.5)
    capture.arm()
    capture._on_block(np.zeros(4800, np.float32), at=99.9)      # from before Record: it is part of the take
    capture.start()
    assert capture.seconds_at(100.0) is None
    late = np.random.default_rng(3).uniform(0, 0.02, 200)
    for n in range(200):                                        # 10 ms each, reported up to 20 ms late
        capture._on_block(np.zeros(480, np.float32), at=100.0 + (n + 1) * 0.01 + (late[n] if n % 4 == 0 else 0.0))
    assert capture.seconds_at(101.0) == pytest.approx(0.1 + 1.0, abs=0.001)


@pytest.mark.parametrize('info, expected', [
    (SimpleNamespace(currentTime=5.0, inputBufferAdcTime=4.96), 99.97), (SimpleNamespace(currentTime=5.0, inputBufferAdcTime=0.0), 100.0),
    (SimpleNamespace(currentTime=0.0, inputBufferAdcTime=0.0), 100.0), (None, 100.0)])
def test_a_driver_is_believed_only_when_what_it_says_can_be(info, expected):
    assert cap.captured_at(100.0, info, 480, RATE) == pytest.approx(expected)


@pytest.mark.parametrize('info, latency, delay', [
    (SimpleNamespace(currentTime=5.0, outputBufferDacTime=5.04), 0.1, 0.04), (SimpleNamespace(currentTime=5.0, outputBufferDacTime=0.0), 0.1, 0.1),
    (None, 'high', 0.0), (None, 7.0, 0.0)])
def test_the_player_says_when_its_last_sample_is_heard(monkeypatch, info, latency, delay):
    from sounddevice import CallbackStop
    stream = SimpleNamespace(start=lambda: None, stop=lambda: None, close=lambda: None, latency=latency)
    player = audio_io.Player(stream_factory=lambda rate, callback, device: stream, own_rate=lambda device: 48000)
    monkeypatch.setattr(audio_io.time, 'perf_counter', lambda: 50.0)
    player.load(np.ones(700, np.float32), 48000)
    player.play()
    out = np.zeros((480, 1), np.float32)
    player._callback(out, 480, info, None)
    assert player.ended_at is None
    with pytest.raises(CallbackStop):
        player._callback(out, 480, info, None)
    assert player.ended_at == pytest.approx(50.0 + delay + 220 / 48000)
    player.play()
    assert player.ended_at is None


class SoundCard:
    """A simulated sound card, for the real player and the real capture: it plays what it is given `out` seconds after it asks
    for it, and hands over what it hears `into` seconds after it was said. Its clock is not the program's. `tells` is whether
    its driver reports the two delays."""

    BLOCK = 480

    def __init__(self, monkeypatch, out, into, tells=True):
        self.t, self.out, self.into, self.tells = 1000.0, out, into, tells
        self.players, self.microphones, self.speaks_from, self.last_heard = [], [], None, None
        for module in (audio_io, cap):
            monkeypatch.setattr(module.time, 'perf_counter', lambda: self.t)

    def info(self, **times):
        times = {name: value + 77.0 if self.tells else 0.0 for name, value in times.items()}
        return SimpleNamespace(currentTime=self.t + 77.0 if self.tells else 0.0, **times)

    def output(self, rate, callback, device):
        stream = SimpleNamespace(latency=self.out if self.tells else 0.0, stop=lambda: self.players.clear(), close=lambda: None)
        stream.start = lambda: self.players.append(callback)
        return stream

    def InputStream(self, callback, **options):
        return SimpleNamespace(start=lambda: self.microphones.append(callback), active=True, close=lambda: None,
                               stop=lambda: self.microphones.clear())

    def said(self, begin):
        """10 ms of the narrator from the moment `begin`: silence, and a steady voice from the moment the sound stops."""
        t = begin + np.arange(self.BLOCK) / RATE
        return np.where((t >= self.speaks_from) if self.speaks_from is not None else np.zeros(self.BLOCK, bool), 0.5, 0.0)

    def step(self):
        from sounddevice import CallbackStop
        for callback in list(self.players):
            out = np.zeros((self.BLOCK, 1), np.float32)
            try:
                callback(out, self.BLOCK, self.info(outputBufferDacTime=self.t + self.out), None)
            except CallbackStop:
                self.players.clear()
            if out.any():
                self.last_heard = self.t + self.out + (np.flatnonzero(out[:, 0])[-1] + 1) / RATE
            elif self.last_heard is not None and self.speaks_from is None:
                self.speaks_from = self.last_heard              # the narrator reads on when the sound stops
        length = self.BLOCK / RATE
        for callback in list(self.microphones):
            begin = self.t - self.into - length
            callback(self.said(begin).astype(np.float32).reshape(-1, 1), self.BLOCK, self.info(inputBufferAdcTime=begin),
                     SimpleNamespace(input_overflow=False, input_underflow=False))
        self.t += length


@pytest.mark.parametrize('out, into, tells, pause', [(0.01, 0.01, True, 0.0), (0.18, 0.04, True, 0.0), (0.05, 0.12, True, 0.0),
                                                     (0.18, 0.04, False, 0.22)])
def test_a_narrator_who_reads_on_when_the_sound_stops_is_joined_there(session, old, monkeypatch, out, into, tells, pause):
    """The real player and capture on a simulated sound card. With delays the driver reports, the first word begins at the
    join. With delays it says nothing about, there is a pause before it, never a word cut off."""
    card = SoundCard(monkeypatch, out, into, tells)
    backend = cap._MicBackend.__new__(cap._MicBackend)
    backend._sd, backend.device, backend.rate, backend.channels, backend.channel = card, 1, RATE, 1, None
    backend._opened, backend.name, backend.hostapi, backend._stream = 1, 'simulated', 'test', None
    monkeypatch.setattr(cap, 'open_capture', lambda *a, **k: cap.Capture(backend, 0.5))
    session.transport.player = audio_io.Player(stream_factory=card.output, own_rate=lambda device: RATE)
    session.punch.now = session.capturing.clock = session.punch.clock = lambda: card.t
    assert session.punch.start(6.0)
    while card.t < 1008.0:
        for _ in range(5):                                      # the window ticks every 50 ms
            card.step()
        session.tick()
    assert session.punch.phase == 'recording' and card.speaks_from is not None
    session.capturing.stop()
    while session.capturing.recording:
        card.step()
        session.tick()
    take = session.current
    after = heard(session, take)[int(round(session.punch.joined_at * RATE)) - RATE // 100:]
    voice = np.flatnonzero(after > 0.45)
    steady = voice[np.searchsorted(voice, RATE // 50):]
    first = steady[0] / RATE - 0.01 if len(steady) else None
    level = after[int((pause + 0.02) * RATE):]
    assert take is not old and first is not None and first <= pause + 0.02 and (level > 0.45).all()
    if pause:
        assert np.abs(after[int(0.02 * RATE):int((pause - 0.02) * RATE)]).max() < 0.01


@pytest.mark.parametrize('own', [44100, 96000])
def test_speakers_that_run_at_another_rate_say_when_it_is_heard_too(monkeypatch, own):
    from sounddevice import CallbackStop
    now = [50.0]
    monkeypatch.setattr(audio_io.time, 'perf_counter', lambda: now[0])

    def factory(rate, callback, device):
        if rate != own:
            raise OSError('this device does not take that rate')
        return SimpleNamespace(start=lambda: None, stop=lambda: None, close=lambda: None, latency=0.1)

    player = audio_io.Player(stream_factory=factory, own_rate=lambda device: own)
    player.load(np.ones(RATE, np.float32), RATE)
    player.play()
    while True:
        try:
            player._callback(np.zeros((441, 1), np.float32), 441,
                             SimpleNamespace(currentTime=now[0], outputBufferDacTime=now[0] + 0.05), None)
        except CallbackStop:
            break
        now[0] += 441 / own
    assert player.ended_at == pytest.approx(50.0 + 1.0 + 0.05, abs=0.002)       # one second of sound, 50 ms on its way


def test_the_purposes_leave_room_to_record_on():
    assert all(p.record_limit > p.max_seconds for p in ac.PURPOSES.values())
