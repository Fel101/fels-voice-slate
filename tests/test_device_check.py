"""tools/device_check.py on a simulated sound card: the real player and capture, with the microphone hearing the speakers after a
known delay. No device is opened. What it says of a real one has to be right the first time, with a person waiting."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from helpers import RATE
from recorder import audio_io
from recorder import capture as cap

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import device_check  # noqa: E402
from device_check import BAD, LOOK, OK, SKIPPED, Check  # noqa: E402

BLOCK = 480


class Desk:
    """A computer with speakers and a microphone beside them. What is played is in the air `out` seconds after it is asked for,
    and handed over `into` seconds after it was heard. `says` is the delay of the output its driver reports, if it is another."""

    def __init__(self, monkeypatch, out=0.05, into=0.02, says=None, volume=0.5):
        self.t, self.out, self.into, self.volume = 1000.0, out, into, volume
        self.says = out if says is None else says
        self.air = np.zeros(400 * RATE, np.float32)
        self.playing, self.listening, self.plugged = [], [], True
        self.noise = np.random.default_rng(5)
        for module in (audio_io, cap):
            monkeypatch.setattr(module.time, 'perf_counter', lambda: self.t)
        monkeypatch.setattr(cap, 'open_capture', self.capture)

    def at(self, moment):
        return int(round((moment - 1000.0) * RATE)) + RATE

    def output(self, rate, callback, device):
        assert rate == RATE
        stream = SimpleNamespace(latency=self.says)
        stream.start = lambda: self.playing.append(callback)
        stream.stop = stream.close = lambda: callback in self.playing and self.playing.remove(callback)
        return stream

    def player(self):
        return audio_io.Player(stream_factory=self.output, own_rate=lambda device: RATE)

    def InputStream(self, callback, **options):
        entry = (callback, SimpleNamespace(active=True))
        stream = entry[1]
        stream.start = lambda: self.listening.append(entry)
        stream.stop = stream.close = lambda: entry in self.listening and self.listening.remove(entry)
        return stream

    def capture(self, source, device, pre_roll=0.0, channel=None):
        if not self.plugged:
            raise OSError('there is no microphone')
        backend = cap._MicBackend.__new__(cap._MicBackend)
        backend._sd, backend.device, backend.rate, backend.channels, backend.channel = self, 1, RATE, 1, None
        backend._opened, backend.name, backend.hostapi, backend._stream = 1, 'simulated', 'test', None
        if source == 'system':
            backend.kind = 'system'
        return cap.Capture(backend, pre_roll)

    def step(self):
        from sounddevice import CallbackStop
        for callback in list(self.playing):
            out = np.zeros((BLOCK, 1), np.float32)
            try:
                callback(out, BLOCK, SimpleNamespace(currentTime=self.t, outputBufferDacTime=self.t + self.says), None)
            except CallbackStop:
                self.playing.remove(callback)
            begin = self.at(self.t + self.out)
            self.air[begin:begin + BLOCK] += out[:, 0] * self.volume
        for callback, stream in list(self.listening):
            if not self.plugged:
                stream.active = False
                continue
            moment = self.t - self.into - BLOCK / RATE
            begin = self.at(moment)
            block = self.air[begin:begin + BLOCK] + self.noise.normal(0, 0.0003, BLOCK).astype(np.float32)
            callback(block.reshape(-1, 1), BLOCK, SimpleNamespace(currentTime=self.t, inputBufferAdcTime=moment),
                     SimpleNamespace(input_overflow=False, input_underflow=False))
        self.t += BLOCK / RATE


@pytest.fixture
def made(session, monkeypatch):
    def make(answers=(), **desk):
        desk = Desk(monkeypatch, **desk)
        answers, said = list(answers), []
        session.transport.player = desk.player()
        for part in (session.capturing, session.punch, session.run, session.room, session.transport):
            part.clock = lambda: desk.t
        session.punch.now = lambda: desk.t
        session.workspace.on_take_added = None

        def rest():
            desk.step()
            desk.step()

        def ask(question):
            answer = answers.pop(0) if answers else ''
            return answer(desk) if callable(answer) else answer

        return Check(session, desk.player(), say=said.append, ask=ask, now=lambda: desk.t, rest=rest), desk
    return make


def marks(results):
    return {name: mark for mark, name, _ in results}


def text(results, name):
    return next(line for _, step, line in results if step == name)


def test_a_computer_that_works_gets_through_all_of_it(made, session):
    check, _ = made()
    results = check.run()
    found = marks(results)
    assert found.pop('unplug') == SKIPPED and set(found.values()) == {OK}, results
    assert set(found) == {'arm', 'meter', 'recording', 'dropouts', 'armed', 'timing', 'punch', 'join', 'hands-free', 'room',
                          'system audio'}
    assert text(results, 'timing').startswith('the sound is heard +0 ms') or text(results, 'timing').startswith('the sound is heard -0 ms')


@pytest.mark.parametrize('desk, mark, expected', [({'out': 0.09, 'says': 0.0}, OK, 90), ({'out': 0.03, 'says': 0.13}, LOOK, -100),
                                                  ({'out': 0.3, 'says': 0.05}, LOOK, 250)])
def test_a_driver_that_does_not_tell_the_truth_is_found_out(made, desk, mark, expected):
    check, _ = made(**desk)
    results = check.run(only=['timing'])
    said = float(text(results, 'timing').split('heard ')[1].split(' ms')[0])
    assert marks(results)['timing'] == mark and said == pytest.approx(expected, abs=3), results


def test_speakers_that_are_off_end_it_at_once(made):
    check, _ = made(volume=0.0)
    results = check.run()
    assert marks(results) == {'arm': OK, 'meter': BAD} and 'Turn them up' in text(results, 'meter')


def test_a_microphone_that_does_not_open_is_said(made):
    check, desk = made()
    desk.plugged = False
    assert marks(check.run()) == {'arm': BAD}


def test_a_microphone_that_is_pulled_out(made, session):
    def back(desk):
        desk.plugged = True
        return ''

    check, desk = made(answers=['y', back])
    say = check.say

    def pull(line):
        say(line)
        if 'Unplug it now' in line:
            check.wait(1.5)
            desk.plugged = False

    check.say = pull
    found = marks(check.run(only=['unplug']))
    assert found['unplug'] == OK and found['plug in'] == OK, check.results


def test_a_step_that_fails_does_not_stop_the_others(made, monkeypatch):
    check, _ = made()
    monkeypatch.setattr(check, 'timing', lambda: 1 / 0)
    found = marks(check.run(only=['timing', 'punch']))
    assert found['timing'] == BAD and found['punch'] == OK, check.results


def test_it_does_not_run_over_remote_desktop(monkeypatch, capsys):
    monkeypatch.setattr(device_check, 'remote', lambda: True)
    monkeypatch.setattr(cap, 'list_microphones', lambda: pytest.fail('a device was looked for'))
    assert device_check.main([]) == 2 and 'at the computer itself' in capsys.readouterr().out


def test_the_microphone_is_chosen_by_its_number():
    entries = [(4, 'One'), (7, 'Two')]
    chosen = [device_check.pick(entries, 4, ask=lambda question, answer=answer: answer, say=lambda line: None)
              for answer in ('2', '', '9', 'x')]
    assert chosen == [7, None, None, None]
