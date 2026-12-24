"""Capture from a microphone (sounddevice) or from a Windows output's loopback (PyAudioWPatch).

WASAPI loopback only delivers audio while something plays, so a silent output stream on the same endpoint keeps the
loopback fed. Without it the capture callback never runs and the take is empty. In testing with the feed, a 1 kHz
test tone at -36 dBFS came back at 1000 Hz and about -43 dBFS RMS over the whole capture.

Libraries are imported lazily so the audio core and the tests run without audio hardware.
"""
import collections
import threading
import time

import numpy as np

from . import devices
from .i18n import tr

# A device that has sent nothing for this long has stopped. Before its first block we allow more time,
# because a cold start can take a moment.
STALL_SECONDS = 2.0
FIRST_BLOCK_SECONDS = 10.0
LONGEST_DELAY = 0.5             # a driver that says sound took longer than this to arrive, in seconds, is not believed
HEARD_LEVEL, SILENT_LEVEL = 0.01, 0.0005        # -40 and -66 dBFS: an input above the first has sound, below the second none


def _mono_levels(x):
    if x.size == 0:
        return -120.0, -120.0
    m = x.mean(axis=1) if x.ndim == 2 else x
    peak = float(np.max(np.abs(m)))
    rms = float(np.sqrt(np.mean(m.astype(np.float64) ** 2)))
    return 20 * np.log10(max(peak, 1e-6)), 20 * np.log10(max(rms, 1e-6))


def captured_at(now, time_info, frames, rate):
    """When the last sample of a block reached the microphone, on the clock `now` is from: `now`, when the block arrived, less
    the time the driver says it took to get here. A driver that says nothing that can be believed gives `now` itself."""
    try:
        delay = time_info.currentTime - time_info.inputBufferAdcTime - frames / rate
    except (AttributeError, TypeError, ZeroDivisionError):
        return now
    return now - delay if 0.0 < delay <= LONGEST_DELAY else now


def _span(x):
    """(lowest, highest) sample of a block's mono mix, for the live waveform."""
    m = x.mean(axis=1) if x.ndim == 2 else x
    return float(m.min()), float(m.max())


# ---- device lists ---------------------------------------------------------------------------------------------------

def list_microphones(every=False):
    """[(index, label)] for input devices: each once by its full name, or with `every` through every Windows audio
    interface (see devices.py)."""
    return devices.entries('input', every)


def default_microphone():
    """The microphone Windows' Sound settings name as the default, or None."""
    return devices.default('input')


def input_channels(device):
    """How many inputs a device has."""
    import sounddevice as sd
    return int(sd.query_devices(device, 'input')['max_input_channels'])


def list_loopbacks():
    """[(index, label)] for WASAPI loopback devices: one per output endpoint."""
    import pyaudiowpatch as pa
    p = pa.PyAudio()
    try:
        return [(d['index'], d['name']) for d in p.get_loopback_device_info_generator()]
    finally:
        p.terminate()


def default_loopback():
    import pyaudiowpatch as pa
    p = pa.PyAudio()
    try:
        return p.get_default_wasapi_loopback()['index']
    finally:
        p.terminate()


# ---- backends -------------------------------------------------------------------------------------------------------

class _MicBackend:
    """One microphone. With `channel`, one input of the device (from 0) is recorded as a mono take: mixing a voice on input 1
    with a silent input 2 halves it, which is 6 dB. Without, the first two inputs are recorded and mixed later. Either way
    the device is opened with all its inputs and the callback takes what is wanted, because not every Windows audio
    interface can open a part of them: WASAPI may refuse two inputs of a device that has eight."""

    kind = 'mic'

    def __init__(self, device, channel=None):
        import sounddevice as sd
        self._sd = sd
        info = sd.query_devices(device, 'input')
        inputs = int(info['max_input_channels'])
        self.device = int(device)
        self.name = info['name']
        self.rate = int(info['default_samplerate'])
        self.channel = channel if channel is not None and 0 <= channel < inputs else None
        self.channels = 1 if self.channel is not None else max(1, min(2, inputs))
        self._opened = max(1, inputs)
        self.hostapi = sd.query_hostapis(info['hostapi'])['name']
        self._stream = None

    def open(self, on_block):
        picked = [self.channel] if self.channel is not None else list(range(self.channels))
        whole = picked == list(range(self._opened))

        def callback(indata, frames, time_info, status):
            block = indata if whole else indata[:, picked]
            at = captured_at(time.perf_counter(), time_info, frames, self.rate)
            on_block(np.array(block, dtype=np.float32), bool(status.input_overflow or status.input_underflow), at)

        self._stream = self._sd.InputStream(device=self.device, samplerate=self.rate, channels=self._opened,
                                            dtype='float32', callback=callback)
        self._stream.start()

    def alive(self):
        return bool(self._stream is not None and self._stream.active)

    def close(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None


class _LoopbackBackend:
    kind = 'system'

    def __init__(self, device):
        import pyaudiowpatch as pa
        self._pa = pa
        self._p = pa.PyAudio()
        try:
            info = self._p.get_device_info_by_index(int(device))
            if not info.get('isLoopbackDevice'):
                raise ValueError(tr('That device is not a loopback device'))
            self.device = int(device)
            self.name = info['name']
            self.rate = int(info['defaultSampleRate'])
            self.channels = int(info['maxInputChannels'])
            self.hostapi = 'Windows WASAPI'
            self._out_index, self._out_channels = self._feed_output()
        except Exception:
            self._p.terminate()
            raise
        self._stream = None
        self._out = None
        self._feed = None
        self._stop_feed = threading.Event()
        self.sample_format = None           # what the loopback was opened with: floating point, or 16-bit if refused

    def _feed_output(self):
        """The output endpoint behind this loopback, found by name; the default output when the name does not match."""
        pa = self._pa
        wasapi = self._p.get_host_api_info_by_type(pa.paWASAPI)['index']
        base = self.name.replace(' [Loopback]', '')
        for i in range(self._p.get_device_count()):
            d = self._p.get_device_info_by_index(i)
            if d['hostApi'] == wasapi and d['maxOutputChannels'] > 0 and d['name'] == base:
                return i, min(2, int(d['maxOutputChannels']))
        d = self._p.get_default_output_device_info()
        return int(d['index']), min(2, int(d['maxOutputChannels']))

    def open(self, on_block):
        pa = self._pa
        try:
            self._out = self._p.open(format=pa.paInt16, channels=self._out_channels, rate=self.rate, output=True,
                                     output_device_index=self._out_index, frames_per_buffer=1024)
            self._stop_feed.clear()
            self._feed = threading.Thread(target=self._keep_fed, name='loopback-feed', daemon=True)
            self._feed.start()

            def callback(in_data, frame_count, time_info, status):
                if self.sample_format == pa.paFloat32:
                    x = np.frombuffer(in_data, dtype='<f4').copy()
                else:
                    x = np.frombuffer(in_data, dtype='<i2').astype(np.float32) / 32768.0
                on_block(x.reshape(-1, self.channels), bool(status & (pa.paInputOverflow | pa.paInputUnderflow)))
                return None, pa.paContinue

            self._stream = self._open_input(callback)
            self._stream.start_stream()
        except Exception:
            self.close()                    # the silent feed stops with it
            raise

    def _open_input(self, callback):
        """The loopback in floating point, which is how Windows mixes what it plays, so nothing is lost before the original
        is saved in 24 bits. 16-bit was asked for until 0.7, and is the fallback for a device that refuses floating point."""
        pa = self._pa
        refused = None
        for sample_format in (pa.paFloat32, pa.paInt16):
            self.sample_format = sample_format
            try:
                return self._p.open(format=sample_format, channels=self.channels, rate=self.rate, input=True,
                                    input_device_index=self.device, frames_per_buffer=1024, stream_callback=callback)
            except OSError as e:            # PortAudio's "Sample format not supported", and the like
                refused = e
        raise refused

    def _keep_fed(self):
        silence = b'\x00' * (1024 * self._out_channels * 2)
        while not self._stop_feed.is_set():
            try:
                self._out.write(silence)
            except Exception:
                return

    def alive(self):
        return bool(self._stream is not None and self._stream.is_active())

    def close(self):
        self._stop_feed.set()
        if self._stream is not None:
            try:
                self._stream.stop_stream()
                self._stream.close()
            finally:
                self._stream = None
        if self._feed is not None:
            self._feed.join(timeout=2)
            self._feed = None
        if self._out is not None:
            try:
                self._out.stop_stream()
                self._out.close()
            finally:
                self._out = None

    def terminate(self):
        self.close()
        self._p.terminate()


# ---- the capture ------------------------------------------------------------------------------------------------------

class Capture:
    """One take in progress. For a microphone, `arm()` opens the input and keeps a pre-roll buffer before `start()`."""

    def __init__(self, backend, pre_roll_seconds=0.0):
        self.backend = backend
        self.pre_roll = float(pre_roll_seconds) if backend.kind == 'mic' else 0.0
        self._lock = threading.Lock()
        self._blocks = []
        self._ring = collections.deque()
        self._ring_frames = 0
        self._recording = False
        self._frames = 0
        self._columns = []                     # (frames so far, lowest, highest) per recorded block: the live waveform
        self._loudness = []                    # (frames so far, RMS dBFS) per recorded block: when the voice was last heard
        self._arrivals = []                    # (frames so far, when the last of them was captured) per block since start()
        self._spooled = 0                      # how many of the blocks new_blocks has handed out
        self.dropouts = 0                      # how many times the device said it lost audio during this take
        self._loudest = np.zeros(2)            # the highest peak so far on each of two inputs
        self._heard_frames = 0
        self.level = (-120.0, -120.0)
        self.armed = False
        self.close_error = None
        self._started = None
        self._last_block = None

    @property
    def rate(self):
        return self.backend.rate

    @property
    def channels(self):
        return self.backend.channels

    @property
    def recording(self):
        return self._recording

    @property
    def elapsed(self):
        return self._frames / self.rate if self.rate else 0.0

    def envelope(self):
        """What has been recorded so far, for drawing: an array of rows (end second, lowest, highest), one per block."""
        with self._lock:
            columns = list(self._columns)
        if not columns or not self.rate:
            return np.zeros((0, 3), dtype=np.float32)
        out = np.array(columns, dtype=np.float64)
        out[:, 0] /= self.rate
        return out.astype(np.float32)

    def loudness(self):
        """How loud what has been recorded is, pre-roll included: rows of (end second, RMS dBFS), one per block."""
        with self._lock:
            rows = list(self._loudness)
        if not rows or not self.rate:
            return np.zeros((0, 2))
        out = np.array(rows, dtype=np.float64)
        out[:, 0] /= self.rate
        return out

    def seconds_at(self, moment):
        """Where in the recording a moment fell, in seconds from its start. `moment` is by time.perf_counter. None until the
        device has sent something since `start`. Blocks arrive a little early or late, so this goes by the middle one of those
        that came within a second of the moment."""
        with self._lock:
            arrivals = list(self._arrivals)
        if not arrivals or not self.rate:
            return None
        near = [at - frames / self.rate for frames, at in arrivals if abs(at - moment) <= 1.0]
        return moment - float(np.median(near or [at - frames / self.rate for frames, at in arrivals[-50:]]))

    def _on_block(self, x, lost=False, at=None):
        """A block from the device. `lost` says the device lost audio just before it. The first block of a stream can say
        that about nothing but the stream starting, so it is not counted. `at` is when its last sample was captured, by
        time.perf_counter; without it, now."""
        levels = _mono_levels(x)
        peaks = np.abs(x).max(axis=0) if x.ndim == 2 and x.shape[1] == 2 and len(x) else None
        with self._lock:
            self.level = levels
            if peaks is not None:
                self._loudest = np.maximum(self._loudest, peaks)
                self._heard_frames += len(x)
            first = self._last_block is None
            self._last_block = time.monotonic()
            if self._recording:
                self.dropouts += bool(lost and not first)
                self._blocks.append(x)
                self._frames += len(x)
                self._arrivals.append((self._frames, time.perf_counter() if at is None else at))
                if len(x):
                    self._columns.append((self._frames, *_span(x)))
                    self._loudness.append((self._frames, levels[1]))
            elif self.pre_roll > 0:
                self._ring.append(x)
                self._ring_frames += len(x)
                while self._ring and self._ring_frames - len(self._ring[0]) >= self.pre_roll * self.rate:
                    self._ring_frames -= len(self._ring.popleft())

    def arm(self):
        if not self.armed:
            self.backend.open(self._on_block)
            self.armed = True

    def start(self):
        with self._lock:
            self._blocks = list(self._ring)
            self._frames = self._ring_frames
            self._columns, self._loudness, frames = [], [], 0
            for block in self._blocks:                    # the pre-roll is part of the take, so it is drawn too
                frames += len(block)
                if len(block):
                    self._columns.append((frames, *_span(block)))
                    self._loudness.append((frames, _mono_levels(block)[1]))
            self._ring.clear()
            self._ring_frames = 0
            self._spooled = 0
            self._arrivals = []
            self.dropouts = 0
            self._recording = True
            self._started = time.monotonic()
            self._last_block = None
        if not self.armed:
            self.backend.open(self._on_block)
            self.armed = True

    def new_blocks(self):
        """The blocks recorded since the last call, for writing to disk as the take goes on."""
        with self._lock:
            blocks = self._blocks[self._spooled:]
            self._spooled = len(self._blocks)
        return blocks

    def only_input(self):
        """1 or 2 when a second of two inputs has passed with sound on that input and none on the other, else None."""
        with self._lock:
            quiet, loud = sorted(self._loudest.tolist())
            if self._heard_frames < self.rate or loud < HEARD_LEVEL or quiet > SILENT_LEVEL:
                return None
            return int(np.argmax(self._loudest)) + 1

    def alive(self):
        return self.backend.alive()

    def stalled(self):
        """True while recording and the device has sent nothing for too long: it has stopped."""
        with self._lock:
            if not self._recording or self._started is None:
                return False
            last_block, started = self._last_block, self._started
        now = time.monotonic()
        if last_block is None:
            return now - started > FIRST_BLOCK_SECONDS
        return now - last_block > STALL_SECONDS

    @property
    def wall_elapsed(self):
        """Seconds since recording started, by the clock. It keeps counting when the device stops sending."""
        started = self._started
        return 0.0 if started is None else time.monotonic() - started

    def stop(self):
        """Stop the device and return the master samples, shape (N,) or (N, channels), float32.

        The audio is already in memory, so a device that fails to close (an unplugged headset, say) must not cost
        it. The error is kept in `close_error` and the samples are returned regardless.
        """
        with self._lock:
            self._recording = False
        self.close_error = None
        try:
            self.backend.close()
        except Exception as e:
            self.close_error = e
        self.armed = False
        with self._lock:
            blocks, self._blocks = self._blocks, []
        if not blocks:
            return np.zeros((0, self.channels), dtype=np.float32)
        x = np.concatenate(blocks)
        del blocks          # the joined copy is all that is kept: a long take is not held twice while it is converted
        x = x.astype(np.float32, copy=False)
        return x[:, 0] if self.channels == 1 else x

    def close(self):
        if self.armed or self._recording:
            self.stop()
        if hasattr(self.backend, 'terminate'):
            self.backend.terminate()


def open_capture(source, device, pre_roll_seconds=0.0, channel=None):
    """Build a Capture for 'mic' (sounddevice input index) or 'system' (PyAudioWPatch loopback index). `channel` picks one
    input of a microphone, counted from 0; None mixes the first two."""
    if source == 'mic':
        backend = _MicBackend(device, channel)
    elif source == 'system':
        backend = _LoopbackBackend(device)
    else:
        raise ValueError(tr('Unknown source: {source}').format(source=source))
    return Capture(backend, pre_roll_seconds)


if __name__ == '__main__':
    import sys
    print('microphones:')
    for index, label in list_microphones():
        print(f'  {index}: {label}')
    print('loopbacks:')
    for index, label in list_loopbacks():
        print(f'  {index}: {label}')
    if len(sys.argv) > 1 and sys.argv[1] in ('mic', 'system'):
        seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
        if len(sys.argv) > 3:
            device = int(sys.argv[3])
        else:
            device = default_microphone() if sys.argv[1] == 'mic' else default_loopback()
        cap = open_capture(sys.argv[1], device)
        cap.start()
        t0 = time.monotonic()
        while time.monotonic() - t0 < seconds:
            time.sleep(0.25)
        x = cap.stop()
        cap.close()
        peak, rms = _mono_levels(x)
        print(f'{sys.argv[1]} capture: {len(x) / cap.rate:.2f} s at {cap.rate} Hz, {cap.channels} ch, '
              f'peak {peak:.1f} dBFS, rms {rms:.1f} dBFS')
