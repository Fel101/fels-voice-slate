"""Try the program with the real microphone, speakers and system audio of this computer. Nobody has to speak.

    python tools/device_check.py [--only arm timing ...] [--list]

It plays made-up sound (tools/synthetic.py) through the speakers and listens with the microphone, so the speakers must be on
and the microphone must hear them. It drives the same session the window does and says what it measured. The tests cannot do
this: they never open a device.

Everything is in a temporary folder with settings of its own, which are deleted at the end, and so is all the microphone heard.
Your recordings and settings are not read or changed. It takes about four minutes, and then offers to open the window with the
same temporary folder for the few things that need eyes. It must run at the computer itself: a remote desktop session has other
devices.
"""
import argparse
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import synthetic  # noqa: E402
from scipy import signal  # noqa: E402

OK, LOOK, BAD, SKIPPED = 'ok', 'LOOK', 'BAD', 'skipped'
LINES = ('The first line of three.', 'The second line of three.', 'The third line of three.')
CLICKS = 6
CLICK_EVERY = 0.5                   # seconds
HEARD_DB = 8.0                      # the microphone hears the speakers when they raise its level by this much
EARLY_MS, LATE_MS = -15.0, 120.0    # Record from here takes over this much too early at worst, or too late
SM_REMOTESESSION = 0x1000
WINDOW = """The window is open with the temporary folder. Look at these, then close it:
  1. Turn on the record key for other programs in Settings, go to another program and press it: a sign on top of everything
     says that it records. Press it again.
  2. With an interface that has several inputs: the list beside the microphone lets you choose one.
  3. With headphones on: record a few seconds of the room, click in the middle of it and press Ctrl+P. You hear what comes
     before, and the countdown ends when the sound does.
  4. Look at the meter: it moves when you tap the desk."""


def click(rate):
    """A sweep of 20 ms: short enough to be placed exactly, and long enough to be heard through a noisy room."""
    t = np.arange(int(0.02 * rate)) / rate
    return (signal.chirp(t, 800.0, 0.02, 6000.0) * np.hanning(len(t)) * 0.8).astype(np.float32)


def click_track(rate):
    """The clicks, half a second apart, the last at the very end of the track. Returns (track, where each one starts)."""
    one = click(rate)
    starts = [int((0.5 + n * CLICK_EVERY) * rate) for n in range(CLICKS)]
    track = np.zeros(starts[-1] + len(one), np.float32)
    for start in starts:
        track[start:start + len(one)] = one
    return track, starts


def find_clicks(heard, rate, about, within=0.4):
    """Where each click begins in what was heard, looking `within` seconds around where it should be; None where there is
    nothing that stands out."""
    one, found = click(rate), []
    match = np.abs(signal.hilbert(signal.fftconvolve(heard, one[::-1], mode='valid')))
    floor = float(np.median(match)) + 1e-12
    for expected in about:
        a, b = max(int(expected - within * rate / 2), 0), min(int(expected + within * rate), len(match))
        best = a + int(np.argmax(match[a:b])) if b > a else None
        found.append(best if best is not None and match[best] > 12 * floor else None)
    return found


class Check:
    """The steps. `speaker` is a second player, for the sound the microphone is to hear. `rest` is what passes the time
    between two looks at the session, which a test replaces."""

    def __init__(self, session, speaker, say=print, ask=input, now=time.perf_counter, rest=lambda: time.sleep(0.02)):
        self.session, self.speaker, self.say, self.ask, self.now, self.rest = session, speaker, say, ask, now, rest
        self.capturing, self.results = session.capturing, []
        self.rate = synthetic.RATE

    # ---- helpers ------------------------------------------------------------------------------------------------------

    def tell(self, mark, name, text):
        self.results.append((mark, name, text))
        self.say(f'  [{mark}] {text}')

    def until(self, done, seconds):
        """Let the session run until `done()` or for so many seconds. Returns whether it was done."""
        end = self.now() + seconds
        while not done():
            if self.now() >= end:
                return False
            self.session.tick()
            self.rest()
        return True

    def wait(self, seconds):
        self.until(lambda: False, seconds)

    def voice(self, seconds, start=0.45):
        """Made-up speech, without the wait before its first sound."""
        rate = self.rate
        return synthetic.take(14.0, rate)[int(start * rate):int((start + seconds) * rate)]

    def speak(self, seconds, start=0.45):
        """Play made-up speech through the speakers, to its end."""
        self.speaker.load(self.voice(seconds, start), self.rate)
        self.speaker.play()
        self.until(lambda: self.speaker.finished or not self.speaker.active, seconds + 3.0)
        self.speaker.stop()

    def stop(self):
        """Press Stop and wait until the take is saved."""
        self.capturing.stop()
        self.until(lambda: not self.capturing.recording, 5.0)
        return self.session.current

    def said(self):
        """The last thing the session said, for a step that did not start."""
        notices = self.session.bus.notices
        return notices[-1].text if notices else self.session.status_text

    # ---- the steps ----------------------------------------------------------------------------------------------------

    def arm(self):
        """The microphone opens, and its meter moves."""
        if not self.capturing.armed:
            self.capturing.toggle_arm()
        if not self.capturing.armed:
            self.tell(BAD, 'arm', f'the microphone did not open: {self.said()}')
            return False
        capture = self.capturing.capture
        self.rate = capture.rate
        self.tell(OK, 'arm', f'{self.capturing.device_label}: {capture.rate} Hz, {capture.channels} channel(s)')
        levels = []

        def listen():
            levels.append(self.capturing.level[1])
            return False

        self.until(listen, 1.5)
        room = float(np.median(levels[len(levels) // 3:]))
        levels.clear()
        self.speaker.load(self.voice(3.0), self.rate)
        self.speaker.play()
        self.until(listen, 3.2)
        self.speaker.stop()
        loud = float(np.percentile(levels, 90))
        heard = loud - room >= HEARD_DB
        self.tell(OK if heard else BAD, 'meter', f'the room is at {room:.0f} dB, and the speakers raise it to {loud:.0f} dB' + (
            '' if heard else ': the microphone does not hear them. Turn them up or move the microphone, and start again'))
        return heard

    def recording(self):
        """A take: its length with the half second before Record and the tail after Stop, and audio that was lost."""
        self.wait(1.0)
        began = self.now()
        if not self.capturing.start():
            return self.tell(BAD, 'recording', self.said())
        self.speak(3.0)
        pressed = self.now() - began
        take = self.stop()
        expected = pressed + 0.5 + self.capturing.tail_seconds
        off = take.seconds - expected
        self.tell(OK if abs(off) < 0.15 else LOOK, 'recording',
                  f'{take.seconds:.2f} s recorded, {expected:.2f} s expected with what came before Record and after Stop')
        lost = 'dropouts' in take.flags
        self.tell(LOOK if lost else OK, 'dropouts', 'the device lost audio on the way' if lost else 'no audio was lost')
        self.tell(OK if self.capturing.armed else BAD, 'armed', 'the microphone is ' + (
            'still open for the next take' if self.capturing.armed else 'closed after the take, though it was armed'))

    def timing(self):
        """How far off Record from here is: where the clicks are in the recording, against where they are believed to be."""
        track, starts = click_track(self.rate)
        errors = []
        for _ in range(2):
            if not self.capturing.start():
                return self.tell(BAD, 'timing', self.said())
            self.wait(0.3)
            self.speaker.load(track, self.rate)
            self.speaker.play()
            self.until(lambda: self.speaker.ended_at is not None, len(track) / self.rate + 3.0)
            ended = self.speaker.ended_at
            if ended is None:
                self.stop()
                return self.tell(BAD, 'timing', 'the sound was not played to its end')
            self.wait(0.6)
            last = self.capturing.capture.seconds_at(ended)
            believed = [last * self.rate - (len(track) - start) for start in starts]
            take = self.stop()
            found = find_clicks(take.mono, self.rate, believed)
            errors += [(at - where) / self.rate * 1000.0 for at, where in zip(found, believed) if at is not None]
        if len(errors) < CLICKS:
            return self.tell(LOOK, 'timing', f'only {len(errors)} of {2 * CLICKS} clicks were heard, so it could not be measured')
        middle, spread = float(np.median(errors)), float(np.ptp(errors))
        good = EARLY_MS <= middle <= LATE_MS and spread < 40.0
        self.tell(OK if good else LOOK, 'timing', f'the sound is heard {middle:+.0f} ms from where the program believes it is '
                                                  f'({len(errors)} clicks, within {spread:.0f} ms of each other). ' + (
            'Below 0 it takes over late enough to lose the start of a word' if middle < EARLY_MS else
            'That is how much pause is added at a join'))

    def punch(self):
        """Record from here, from the seconds before it to the new take."""
        workspace, punch = self.session.workspace, self.session.punch
        old = workspace.add_take(synthetic.take(14.0, self.rate), self.rate, 'mic', {'name': 'made up'})
        if not punch.start(8.0):
            return self.tell(BAD, 'punch', self.said())
        if not self.until(lambda: punch.phase == 'recording', 12.0):
            return self.tell(BAD, 'punch', f'it never took over: {self.session.status_text}')
        self.wait(0.3)
        self.speak(3.0)
        take = self.stop()
        kept = take is not old and 'punched' in take.flags and old in workspace.takes
        self.tell(OK if kept else BAD, 'punch', f'a new take of {take.seconds:.1f} s, joined at {punch.joined_at:.1f} s; the one '
                                               'before it is unchanged' if kept else f'no new take: {self.session.status_text}')
        if not kept:
            return
        join = take.history.edits[-1]
        after = take.mono[int(join['end_seconds'] * self.rate):]
        begin, loud = after[:int(0.2 * self.rate)], after[int(0.3 * self.rate):]
        rest = 20 * np.log10((np.sqrt(np.mean(begin ** 2)) + 1e-9) / (np.sqrt(np.mean(loud ** 2)) + 1e-9))
        self.tell(OK if rest < -6 else LOOK, 'join', f'the first 0.2 s after the join are {rest:.0f} dB against the reading that '
                                                    'follows (what was played before must not be heard there)')
        # with speakers instead of headphones the room still rings a little, which is why this only says LOOK

    def hands_free(self):
        """A run through a script of three lines: counted in, read by the speakers, stopped by the pause."""
        session = self.session
        session.script.load_text('\n'.join(LINES))
        session.run.set_options(next_line=True, stop_after_pause=True, pause_seconds=1.5, auto_start=True, count_in=3)
        session.record_pressed()
        read = 0
        for number in range(1, len(LINES) + 1):
            if not self.until(lambda: self.capturing.recording and not self.capturing.finishing, 8.0):
                self.tell(BAD, 'hands-free', f'line {number} did not start: {self.said()}')
                break
            self.wait(0.5)
            self.speak(2.5)
            if not self.until(lambda: not self.capturing.recording, 8.0):
                self.tell(BAD, 'hands-free', f'line {number} did not stop after the pause: is the room quiet enough?')
                break
            read += 1
        session.run.end()
        self.until(lambda: not self.capturing.recording, 5.0)
        lines = [take.meta.get('script_line') for take in session.workspace.takes[:read]][::-1]
        if read == len(LINES):
            good = lines == list(LINES)
            self.tell(OK if good else BAD, 'hands-free', 'three lines read, each stopped by itself after its pause' if good
                      else f'the takes do not have their lines: {lines}')
        session.run.set_options(auto_start=False, stop_after_pause=False)
        session.script.load_text('')

    def room(self):
        """The room and level check, with the speakers reading the sentence."""
        room = self.session.room
        if not room.start():
            return self.tell(BAD, 'room', self.said())
        self.until(lambda: room.phase == 'speak', 8.0)
        self.speak(4.0)
        self.until(lambda: not room.active, 20.0)
        found = room.result
        if found is None:
            return self.tell(BAD, 'room', f'it did not finish: {self.session.status_text}')
        self.tell(OK if found.heard else LOOK, 'room', f'voice at {found.speech_db:.0f} dB ({found.level}), room at '
                                                       f'{found.floor_db:.0f} dB ({found.room}), peak {found.peak_dbfs:.0f} dB '
                                                       f'({found.headroom}), hum: {found.hum or "none"}')

    def system(self):
        """What the computer plays, recorded without a microphone."""
        self.capturing.release_input()
        self.capturing.set_source('system')
        try:
            if not self.capturing.start():
                return self.tell(BAD, 'system audio', self.said())
            self.wait(0.5)
            self.speak(3.0)
            take = self.stop()
            level = 20 * np.log10(np.abs(take.mono).max() + 1e-9)
            lost = 'dropouts' in take.flags
            self.tell(BAD if level < -50 else LOOK if lost else OK, 'system audio',
                      f'{take.seconds:.1f} s at {take.rate} Hz, peak {level:.0f} dB' + (', with audio lost on the way' if lost else ''))
        finally:
            self.capturing.set_source('mic')

    def unplug(self):
        """A USB microphone that is pulled out during a take."""
        if self.ask('Is the microphone one you can unplug (USB)? [y/N] ').strip().lower() not in ('y', 'yes'):
            return self.tell(SKIPPED, 'unplug', 'not a microphone that can be unplugged')
        if not self.capturing.start():
            return self.tell(BAD, 'unplug', self.said())
        self.say('  Recording. Unplug it now.')
        if not self.until(lambda: not self.capturing.recording, 40.0):
            self.stop()
            return self.tell(BAD, 'unplug', 'the program did not notice within 40 seconds')
        take = self.session.current
        good = 'interrupted' in take.flags and take.seconds > 0.5
        self.tell(OK if good else BAD, 'unplug', f'{take.seconds:.1f} s were saved and the take is marked interrupted' if good
                  else f'what was recorded is not there as it should be: {self.session.status_text}')
        self.ask('Plug it in again, wait for the sound Windows makes, and press Enter. ')
        self.capturing.release_input()
        self.capturing.refresh_devices()
        if not self.capturing.start():
            return self.tell(BAD, 'plug in', f'it does not record after Refresh devices: {self.said()}')
        self.wait(1.5)
        self.tell(OK, 'plug in', f'it records again after Refresh devices: {self.stop().seconds:.1f} s')

    STEPS = ('arm', 'recording', 'timing', 'punch', 'hands_free', 'room', 'system', 'unplug')

    def run(self, only=None):
        """Every step, or those named. A step that fails with an error is reported and the next one goes on."""
        for name in self.STEPS:
            if only and name not in only and name != 'arm':         # the others need the microphone's rate
                continue
            step = getattr(self, name)
            self.say(f'\n{step.__doc__}')
            try:
                if step() is False:                                 # nothing after this can be measured
                    break
            except Exception as e:
                self.tell(BAD, name, f'{type(e).__name__}: {e}')
                self.session.run.end()
                self.session.room.end()
                self.capturing.close_capture()
                self.speaker.stop()
        return self.results


def remote():
    """Whether this is a remote desktop session, which has the other computer's devices or none."""
    return sys.platform == 'win32' and bool(ctypes.windll.user32.GetSystemMetrics(SM_REMOTESESSION))


def pick(entries, default, ask=input, say=print):
    """Let the person choose a microphone by its number. Returns its index, or None for Windows' default."""
    for number, (index, name) in enumerate(entries, start=1):
        say(f'  {number}. {name}' + ('   (the default)' if index == default else ''))
    answer = ask('Which microphone? Its number, or Enter for the default: ').strip()
    return entries[int(answer) - 1][0] if answer.isdigit() and 0 < int(answer) <= len(entries) else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--only', nargs='*', choices=Check.STEPS, help='only these steps')
    parser.add_argument('--list', action='store_true', help='say which steps there are, and open nothing')
    args = parser.parse_args(argv)
    if args.list:
        for name in Check.STEPS:
            print(f'{name:12}{getattr(Check, name).__doc__}')
        return 0
    if remote():
        print('This is a remote desktop session, so it has no microphone of this computer. Run it at the computer itself.')
        return 2
    from recorder import capture, settings
    from recorder.audio_io import Player
    from recorder.jobs import Jobs
    from recorder.session import Session
    from recorder.store import Library

    print('Close Voice Slate first. This plays sound through your speakers for about four minutes, and listens with the '
          'microphone.\nWhat it records is deleted at the end.\n')
    entries = capture.list_microphones()
    names = [name for _, name in entries]
    if not entries:
        print('Windows lists no microphone.')
        return 1
    chosen = pick(entries, capture.default_microphone())
    if input('Turn the speakers on, to about the loudness of someone talking. Ready? [Y/n] ').strip().lower().startswith('n'):
        return 0
    with tempfile.TemporaryDirectory(prefix='voice-slate-check-', ignore_cleanup_errors=True) as folder:
        work = Path(folder)
        settings_file = work / 'settings.json'
        settings.update({'root': str(work / 'clips')}, settings_file)
        session = Session(settings_file=settings_file, jobs=Jobs(), player=Player(), library=Library(work / 'clips'))
        try:
            session.workspace.on_take_added = None              # no draft transcripts: nothing here is speech
            session.workspace.add_speaker('Device check')
            if chosen is not None:
                session.capturing.select_device(chosen)
            check = Check(session, Player())
            repeated = sorted({name for name in names if names.count(name) > 1})
            check.tell(LOOK if repeated else OK, 'list', f'{len(entries)} microphone(s) listed' + (
                f', these more than once: {", ".join(repeated)}' if repeated else ', each once'))
            results = check.run(args.only)
        finally:
            session.capturing.close_capture()
            session.close()
        print('\nIn short:')
        for mark, name, text in results:
            print(f'  {mark:8}{name:14}{text}')
        if not args.only and not input('\nOpen the window for the four things that need eyes? [Y/n] ').strip().lower().startswith('n'):
            print(WINDOW)
            subprocess.run([sys.executable, '-m', 'recorder'], cwd=ROOT,
                           env={**os.environ, 'VOICE_SLATE_SETTINGS': str(settings_file)})
    print(f'Some of what it recorded could not be deleted. It is in {work}' if work.exists() else
          'Everything it recorded has been deleted.')
    return 1 if any(mark == BAD for mark, _, _ in results) else 0


if __name__ == '__main__':
    sys.exit(main())
