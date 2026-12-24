"""Record from here: punch and roll, the narrator's way of putting a slip right.

The seconds before the playhead are played, and the recording takes over from there, so the reading goes on in the same voice
and at the same pace. What comes out is a new take: the old one up to that point, then what was just recorded, with the place
where they meet as an ordinary cut (core/punch.py). The take before it, kept or not, and its original are never changed.

The microphone is open from before the first sound is played until Stop, and all of it is recorded; where the new recording
takes over is worked out from when the last sample was heard and when each block was captured, both by the clock the sound
drivers' own delays are measured on. What a driver does not say makes the pause a little longer and never cuts a word: the
sound is then heard later, and captured earlier, than this believes.

It works on top of the recording (capturing.py), which asks it for the take when it ends. Like the rest of the session it has
no timers: `tick` moves it on.
"""
import math
import time

import numpy as np

from .. import settings
from ..core import analysis
from ..core import punch as core
from ..core.render import master_to_edited, segments_of
from ..i18n import tr

PUNCH_KEYS = ('Ctrl+P', 'Ctrl+Shift+P')     # the second when the record key is the first, which 1.1 allowed
MIN_BEFORE_SECONDS = 0.5            # less than this kept before the playhead is nothing to read on from
MIN_ROOM_SECONDS = 1.0              # less than this left of the longest recording is not worth starting for
LATE_SECONDS = 3.0                  # an output that has not come to the end this long after it should has stopped
HEAR_JOIN_SECONDS = 2.0             # the playhead is left this far before the join, so that Play lets it be heard

AS_IT_WAS = 'Stopped before the recording took over. The take is as it was.'
SOUND_STOPPED = 'The sound stopped before the recording took over. The take is as it was.'
WHERE = ('Put the playhead just before the mistake, in the pause before the sentence, and choose Record from here again. You '
         'hear the seconds before it, and the recording takes over from there.')


def punch_key(record_key):
    """The key of Record from here: never the record key."""
    return next(key for key in PUNCH_KEYS if key.lower() != str(record_key).strip().lower())


class Punch:
    def __init__(self, bus, workspace, editor, transport, capturing, settings_file=None, clock=time.monotonic,
                 now=time.perf_counter):
        self.bus = bus
        self.workspace = workspace
        self.editor = editor
        self.transport = transport
        self.capturing = capturing
        self.settings_file = settings_file
        self.clock = clock
        self.now = now                      # the clock the sound is timed by (audio_io.Player.ended_at, Capture.seconds_at)
        self.roll_seconds = settings.roll_seconds(settings.load(settings_file))
        self.joined_at = 0.0                # where the last new take was joined, counted as it sounds
        self._shown = None
        self._clear()

    def _clear(self):
        self.phase = None                   # 'opening' until the microphone sends sound, 'rolling', then 'recording'
        self.take = None                    # the take that is recorded again from a point in it
        self.at = 0.0                       # that point, on its original's timeline
        self._before = None                 # its samples up to there
        self._edits = []
        self._roll = self._outline = np.zeros(0, dtype=np.float32)
        self._heard = 0.0                   # how long what is kept of it is, after its cuts
        self._started = 0.0
        self._takeover = None               # where in the new recording it took over, in seconds

    # ---- state --------------------------------------------------------------------------------------------------------

    @property
    def active(self):
        return self.phase is not None

    @property
    def waiting(self):
        """True until the new recording has taken over: stopping now leaves everything as it was."""
        return self.phase in ('opening', 'rolling')

    @property
    def seconds_left(self):
        """Whole seconds until the recording takes over, or None once it has."""
        if not self.waiting:
            return None
        played = self.transport.player.position if self.phase == 'rolling' else 0.0
        return max(1, math.ceil(self.roll_length - played - 1e-9))

    @property
    def roll_length(self):
        """How long what is played first is, in seconds."""
        return len(self._roll) / self.take.rate if self.take is not None else 0.0

    def set_roll(self, value):
        """How much is played before the recording takes over, kept between 1 and 10 seconds."""
        self.roll_seconds = settings.roll_seconds({'roll_seconds': value})
        settings.update({'roll_seconds': self.roll_seconds}, self.settings_file)
        self.bus.notify('settings')

    # ---- what the window shows while it records -------------------------------------------------------------------------

    def position(self, recorded):
        """How long the new take is after `recorded` seconds of the recording, counted as it will sound."""
        if self.phase == 'recording':
            return self._heard + max(recorded - self._takeover, 0.0)
        if self.phase == 'rolling':
            return max(self._heard - self.roll_length + self.transport.player.position, 0.0)
        return max(self._heard - self.roll_length, 0.0)

    def outline(self, rows):
        """The outline of the new take so far: what is kept of the old one, then what `rows` say has been recorded."""
        if self.phase != 'recording' or rows is None or not len(rows):
            return self._outline
        new = rows[rows[:, 0] > self._takeover].copy()
        new[:, 0] += self._heard - self._takeover
        return np.vstack([self._outline, new])

    # ---- beginning ------------------------------------------------------------------------------------------------------

    def point(self):
        """Where Record from here would take over: the sound being heard, the start of the selection, or the playhead."""
        head = self.transport.head
        if head is not None:
            return head
        return self.editor.sel[0] if self.editor.sel is not None else self.editor.playhead

    def start(self, at=None):
        """Record the open take again from `at` seconds on its original's timeline, or from where the playhead is. Returns
        False, having said why, when it cannot."""
        take, capturing = self.workspace.current, self.capturing
        if take is None or self.active or capturing.recording:
            return False
        at = self.point() if at is None else at
        self.transport.stop()
        if capturing.source != 'mic':
            self.bus.notice('info', 'Record from here', 'Choose Microphone first: Record from here goes on with a voice, and '
                                                        'system audio would record what it plays.')
            return False
        try:
            samples = take.samples                  # read from the disk, if it is not in memory
        except OSError as e:
            self.bus.notice('error', 'Record from here', str(e))
            return False
        mono, rate, rules = take.mono, take.rate, take.purpose
        at = min(max(analysis.quietest_near(mono, rate, at), 0.0), take.seconds)
        end = int(round(at * rate))
        edits = core.edits_before(take.history.edits, at)
        heard = core.heard_before(mono[:end], rate, edits, take.history.fade_ms, take.history.chain['level']['gain_db'])
        if len(heard) < MIN_BEFORE_SECONDS * rate:
            self.bus.notice('info', 'Record from here', WHERE)
            return False
        if len(heard) / rate > rules.record_limit - MIN_ROOM_SECONDS:
            self.bus.notice('info', 'Record from here', tr(
                'What is kept before the playhead is as long as a recording of this purpose can be ({seconds} s), so there is '
                'no room for more. Split the take, or choose another purpose for it on the Clip tab.').format(
                    seconds=f'{rules.record_limit:g}'))
            return False
        self.take, self.at, self._before, self._edits = take, end / rate, samples[:end], edits
        self._heard, self._roll = len(heard) / rate, core.roll_of(heard, rate, self.roll_seconds)
        self._outline = core.outline_of(heard, rate)
        self._takeover, self.phase = None, 'opening'
        if not capturing.start(joined=self):        # it said why
            self._end()
            return False
        self._started = self.clock()
        return True

    def check(self, capture):
        """Whether what this device records can go on from the take. Raises ValueError saying why not."""
        if capture.rate != self.take.rate:
            raise ValueError(tr('This take was recorded at {take} kHz, and the microphone chosen records at {device} kHz, so one '
                                'cannot go on from the other. Choose the microphone the take was made with, or set this one to '
                                '{take} kHz in Windows.').format(take=f'{self.take.rate / 1000:g}',
                                                               device=f'{capture.rate / 1000:g}'))

    def _play(self):
        """The microphone is sending: play the seconds before the point."""
        player = self.transport.player
        self.phase, self._started = 'rolling', self.clock()
        try:
            player.load(self._roll, self.take.rate)
            player.play(0.0)
        except Exception as e:                      # the sound library's own errors; a missing output is the usual one
            self.cancel()
            self.bus.notice('error', 'Could not play', tr('The sound could not be played: {error}').format(error=e))
            return
        self.transport.say_where_it_plays()         # through the speakers, the microphone would hear it
        self.bus.notify('run')

    # ---- the loop ---------------------------------------------------------------------------------------------------------

    def tick(self):
        if not self.active:
            return
        capture = self.capturing.capture
        if capture is None or not capture.recording:
            self._end()                             # it ended without asking for the take
            return
        if self.phase == 'opening':
            if capture.seconds_at(self.now()) is not None:
                self._play()
        elif self.phase == 'rolling':
            ended = self.transport.player.ended_at
            if ended is not None and self.now() >= ended:
                self._take_over(capture.seconds_at(ended))
            elif self.clock() - self._started > self.roll_length + LATE_SECONDS:
                self.cancel(SOUND_STOPPED)
        shown = self.seconds_left
        if shown != self._shown:
            self._shown = shown
            self.bus.notify('run')

    def _take_over(self, moment):
        self._takeover, self.phase = max(moment, 0.0), 'recording'
        self.transport.player.stop()
        self.bus.status(tr('Recording from {seconds} s on. Press {key} or Stop when finished.').format(
            seconds=f'{self._heard:.1f}', key=self.capturing.record_key))
        self.bus.notify('run')

    def cancel(self, message=AS_IT_WAS):
        """Stop before the recording has taken over: nothing is saved and nothing has changed."""
        if self.waiting:
            self.capturing.finish_take()
            self.bus.status(message)

    # ---- the end ------------------------------------------------------------------------------------------------------------

    def _end(self):
        waiting = self.waiting
        self._clear()
        if waiting:
            self.transport.player.stop()
        self.bus.notify('run')

    def add(self, samples, rate, source, device, flags=(), script_line=None, markers=()):
        """The recording has ended (Capturing.finish_take): make the new take of it. Returns None when it ended before it had
        taken over, with nothing to add."""
        if self.waiting or len(samples) <= int(round(self._takeover * rate)):
            if 'interrupted' in flags:
                self.bus.status('The microphone stopped before the recording took over. The take is as it was.')
            self._end()
            return None
        first = int(round(self._takeover * rate))
        lead = min(first, int(core.LEAD_SECONDS * rate))
        begin = (first - lead) / rate               # in the recording, what the new take has first
        at, earlier = self.at, self.take
        added = {'before': self._before, 'edits': self._edits, 'after': samples[first - lead:], 'lead': lead / rate,
                 'markers': [at + moment - begin for moment in markers if moment >= self._takeover]}
        self.joined_at = self._heard
        self._end()                                 # before the new take opens, which may take a while
        take = self.workspace.add_joined(earlier, at, rate, source, device, flags, **added)
        self.editor.set_playhead(self._before_join(take, at))
        return take

    @staticmethod
    def _before_join(take, at):
        """A moment a little before the join, on the new take's timeline, with the cuts before it counted out."""
        segments = segments_of(take.mono, take.rate, take.history.edits)
        wanted = master_to_edited(at, segments, take.rate) - HEAR_JOIN_SECONDS
        place = 0.0
        for a, b in segments:
            length = (b - a) / take.rate
            if wanted <= length:
                return a / take.rate + max(wanted, 0.0)
            wanted, place = wanted - length, b / take.rate
        return place
