"""Pure audio helpers: measurements, cuts with joins, loudness, keep rules. No devices and no files.

Times in an edit list are seconds on the master timeline (the untouched capture), so edits survive undo and redo.
The edit recipe itself (core/edits.py), the processing chain (core/chain.py) and the render pipeline (core/render.py)
build on these.
"""
import math
from dataclasses import dataclass
from math import gcd

import numpy as np
from scipy.signal import resample_poly

from .i18n import tr

EXPORT_RATE = 24000             # the kept clip of a Reference or a Sentence; see PURPOSES
MIN_SECONDS = 6.0               # below this a clip cannot be kept as a reference
TARGET_MIN_SECONDS = 10.0       # the range the meter marks green
TARGET_MAX_SECONDS = 25.0       # above this a warning, still fine up to the hard maximum
MAX_SECONDS = 40.0              # longer clips cannot be kept
MIN_SELECTION_SECONDS = 0.020   # shorter selections are ignored (accidental clicks)
SNAP_SECONDS = 0.005            # cut points move to the nearest zero crossing within this window
DEFAULT_FADE_MS = 10
MAX_FADE_MS = 50
CLIP_FLAG = 0.999               # any sample this close to full scale flags the take
CLIP_LAB = 0.995                # the clipped-sample measure: more than 0.1% of samples this close to full scale is flagged
SILENT_DB = -50.0               # RMS below this cannot be kept
QUIET_DB = -35.0                # advisory
FRAME_SECONDS = 0.02
SILENCE_FRAME_DB = -45.0        # a 20 ms frame quieter than this counts as silence
MOSTLY_SILENT = 0.40
TRANSCRIPT_MIN, TRANSCRIPT_MAX = 3, 600     # characters; a clip needs a transcript of this length to be kept


@dataclass(frozen=True)
class Purpose:
    """What the clips are for, which decides how long they may be and how they are kept.

    `record_limit` is longer than `max_seconds` on purpose: a take that runs over is trimmed or split afterwards, so a
    recording never stops in the middle of a sentence just because it passed the length a kept clip can have.
    """
    key: str
    name: str
    about: str
    min_seconds: float          # shorter clips cannot be kept
    best_from: float            # the range the meter marks green
    best_to: float
    max_seconds: float          # longer clips cannot be kept
    record_limit: float         # a recording stops by itself here
    export_rate: int
    bit_depth: int
    own_rate: bool = False      # never above the recording's own rate: resampling up adds no detail

    def rate_for(self, recorded_rate):
        """The sample rate a clip recorded at `recorded_rate` is kept at."""
        return min(self.export_rate, int(recorded_rate)) if self.own_rate else self.export_rate

    @property
    def subtype(self):
        return f'PCM_{self.bit_depth}'


PURPOSES = {
    'reference': Purpose('reference', 'Reference', 'One good clip of a voice, for a text-to-speech tool',
                         MIN_SECONDS, TARGET_MIN_SECONDS, TARGET_MAX_SECONDS, MAX_SECONDS, 120.0, EXPORT_RATE, 16),
    'sentence': Purpose('sentence', 'Sentence', 'One sentence per take, for a dataset or voice banking',
                        1.0, 2.0, 10.0, 15.0, 60.0, EXPORT_RATE, 16),
    'audition': Purpose('audition', 'Audition', 'A full performance, kept at the best quality',
                        3.0, 30.0, 180.0, 600.0, 900.0, 48000, 24, own_rate=True),
}
DEFAULT_PURPOSE = 'reference'


def purpose_of(key):
    """The Purpose named `key`. Anything else, such as a clip kept before purposes existed, is a Reference."""
    return PURPOSES.get(key, PURPOSES[DEFAULT_PURPOSE]) if isinstance(key, str) else PURPOSES[DEFAULT_PURPOSE]


def to_mono(x):
    x = np.asarray(x, dtype=np.float32)
    return x if x.ndim == 1 else x.mean(axis=1, dtype=np.float32)


def _db(value):
    return 20.0 * math.log10(max(float(value), 1e-12))


BLOCK = 1 << 20     # samples worked on at a time, so a long recording is measured without copies of all of it in 64-bit numbers


def frame_energy(x, rate):
    """The mean square of each 20 ms frame of the mono mix, the last partial frame dropped. Worked out a block at a time,
    so that an hour of audio needs a few megabytes here and not gigabytes. Every level measure reads it, so a caller that
    measures one clip several ways works it out once and passes it on."""
    m = to_mono(x)
    frame = max(1, int(rate * FRAME_SECONDS))
    count = len(m) // frame
    out = np.empty(count, dtype=np.float64)
    step = max(1, BLOCK // frame)
    for first in range(0, count, step):
        last = min(first + step, count)
        chunk = m[first * frame:last * frame].reshape(-1, frame).astype(np.float64)
        out[first:last] = np.mean(chunk ** 2, axis=1)
    return out


def energy_db(energy):
    """Frame levels in dB from frame_energy."""
    return 20.0 * np.log10(np.sqrt(energy) + 1e-12)


def measure(x, rate, energy=None):
    """Level and length measurements on the mono mix. Clipping is counted at the flag level and at the 0.1% level.
    `energy` is frame_energy of the same clip, when it has been worked out already."""
    m = to_mono(x)
    n = len(m)
    if n == 0 or not rate:
        return {'seconds': 0.0, 'peak_dbfs': -240.0, 'rms_dbfs': -240.0, 'clipped': False,
                'clipped_fraction': 0.0, 'silence_fraction': 1.0}
    energy = frame_energy(m, rate) if energy is None else energy
    squares = flagged = near = 0
    for first in range(0, n, BLOCK):
        chunk = m[first:first + BLOCK].astype(np.float64)
        squares += float(np.dot(chunk, chunk))
        size = np.abs(chunk)
        flagged += int(np.count_nonzero(size >= CLIP_FLAG))
        near += int(np.count_nonzero(size >= CLIP_LAB))
    if not energy.size:                     # shorter than one frame: the clip is its own frame
        energy = np.array([squares / n])
    return {
        'seconds': round(n / rate, 3),
        'peak_dbfs': round(_db(max(float(m.max()), -float(m.min()))), 2),
        'rms_dbfs': round(_db(math.sqrt(squares / n)), 2),
        'clipped': flagged > 0,
        'clipped_fraction': round(near / n, 6),
        'silence_fraction': round(float(np.mean(energy_db(energy) < SILENCE_FRAME_DB)), 3),
    }


def _resample_plan(rate_in, rate_out):
    g = gcd(int(rate_in), int(rate_out))
    up, down = int(rate_out) // g, int(rate_in) // g
    # SciPy's filter reaches 10 * max(up, down) samples either side at the higher rate: this many input samples, rounded up
    # to a whole number of `down`, so that every block starts on an input sample that has an output sample of its own.
    reach = -(-(10 * max(up, down) + 1) // up) + 4
    pad = -(-reach // down) * down
    block = max(BLOCK // down, 1) * down
    return up, down, pad, block


def resample_blocks(x, rate_in, rate_out):
    """Polyphase resampling (SciPy), a block at a time: each block is resampled with enough of its neighbours either side
    for the filter to see what it would see in the whole recording, so the pieces join into exactly what one call over
    everything gives (to float rounding), without a 64-bit copy of everything. Yields the output in order, as float32."""
    x = np.asarray(x)
    up, down, pad, block = _resample_plan(rate_in, rate_out)
    n = len(x)
    total = -(-n * up // down)
    for first in range(0, n, block):
        last = min(first + block, n)
        a, b = max(first - pad, 0), min(last + pad, n)
        out = resample_poly(np.asarray(x[a:b], dtype=np.float64), up, down, axis=0)
        offset = (first - a) * up // down
        end = total if last == n else last * up // down
        yield out[offset:offset + end - first * up // down].astype(np.float32)


def resample(x, rate_in, rate_out):
    """Polyphase resampling (SciPy). A long input is done a block at a time (resample_blocks)."""
    if rate_in == rate_out:
        return np.array(x, dtype=np.float32)
    x = np.asarray(x)
    if len(x) <= 2 * BLOCK:
        g = gcd(int(rate_in), int(rate_out))
        return resample_poly(np.asarray(x, dtype=np.float64), int(rate_out) // g, int(rate_in) // g).astype(np.float32)
    up, down, _, _ = _resample_plan(rate_in, rate_out)
    out = np.empty((-(-len(x) * up // down),) + x.shape[1:], dtype=np.float32)
    at = 0
    for piece in resample_blocks(x, rate_in, rate_out):
        out[at:at + len(piece)] = piece
        at += len(piece)
    return out


def _snap(mono, index, rate):
    """Move a cut point to the nearest sign change of the mono mix within SNAP_SECONDS. Edges of the clip stay put."""
    n = len(mono)
    if index <= 0 or index >= n:
        return index
    w = max(1, int(SNAP_SECONDS * rate))
    lo, hi = max(1, index - w), min(n - 1, index + w)
    signs = np.signbit(mono[lo - 1:hi + 1])
    changes = np.nonzero(signs[1:] != signs[:-1])[0]
    if changes.size == 0:
        return index
    candidates = lo + changes          # first sample after each sign change
    return int(candidates[np.argmin(np.abs(candidates - index))])


def cut_ranges(edits, rate, n, mono=None):
    """Edit list (master seconds) -> sorted, merged sample ranges [(start, end)] of its cuts, snapped to zero crossings.

    Entries with another operation (silence, fade, gain) are not cuts and are ignored here.
    """
    ranges = []
    for e in edits or []:
        if e.get('op', 'cut') != 'cut':
            continue
        a = max(0, int(round(float(e['start_seconds']) * rate)))
        b = min(n, int(round(float(e['end_seconds']) * rate)))
        if b - a >= MIN_SELECTION_SECONDS * rate:
            ranges.append((a, b))
    if mono is not None:
        ranges = [(_snap(mono, a, rate), _snap(mono, b, rate)) for a, b in ranges]
    ranges.sort()
    merged = []
    for a, b in ranges:
        if b <= a:
            continue
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def kept_segments(ranges, n):
    segments, pos = [], 0
    for a, b in ranges:
        if a > pos:
            segments.append((pos, a))
        pos = b
    if pos < n:
        segments.append((pos, n))
    return segments


def join_overlaps(segments, rate, fade_ms=DEFAULT_FADE_MS):
    """How many samples each kept segment shares with what comes before it in the edited clip: the crossfade, or less where a side
    is too short for it. The first shares none."""
    fade = int(round(min(max(float(fade_ms), 0.0), MAX_FADE_MS) / 1000.0 * rate))
    overlaps, length = [], 0
    for a, b in segments:
        k = min(fade, length // 2, (b - a) // 2)
        overlaps.append(k)
        length += b - a - k
    return overlaps


def render(x, rate, edits=(), fade_ms=DEFAULT_FADE_MS, snap_to=None):
    """Master samples plus cuts -> edited samples in the same channel layout. Each join is a short crossfade.

    Cut points snap to zero crossings of `snap_to` (the master's mono mix by default), so a caller that has changed
    the samples first (fades, silence) still cuts at the same places as everything that draws or maps the cuts.
    """
    x = np.asarray(x, dtype=np.float32)
    mono = to_mono(x) if snap_to is None else snap_to
    n = len(mono)
    ranges = cut_ranges(edits, rate, n, mono)
    if not ranges:
        return x.copy()
    segments = kept_segments(ranges, n)
    if not segments:
        raise ValueError('A cut cannot remove the whole clip')
    pieces = [x[a:b] for a, b in segments]
    result = pieces[0].copy()
    for nxt, k in zip(pieces[1:], join_overlaps(segments, rate, fade_ms)[1:]):
        if k < 1:
            result = np.concatenate([result, nxt])
            continue
        ramp = np.linspace(0.0, 1.0, k, dtype=np.float32)
        if result.ndim == 2:
            ramp = ramp[:, None]
        seam = result[-k:] * (1.0 - ramp) + nxt[:k] * ramp
        result = np.concatenate([result[:-k], seam, nxt[k:]])
    return result


TARGET_VOICED_DB = -20.0        # Normalize level aims the voiced part at this RMS
NORMALIZE_PEAK = 0.95           # and, without the limiter, never lets a peak pass this


def voiced_rms_db(x, rate, energy=None):
    """RMS of the voiced part only: 20 ms frames within 30 dB of the loudest frame and above the silence floor. `energy` is
    frame_energy of the same clip, when it has been worked out already."""
    energy = frame_energy(x, rate) if energy is None else energy
    if not energy.size:
        m = to_mono(x).astype(np.float64)
        return _db(math.sqrt(float(np.mean(m * m))) if len(m) else 0.0)
    rms = np.sqrt(energy)
    frame_db = 20.0 * np.log10(rms + 1e-12)
    voiced = frame_db > max(SILENCE_FRAME_DB, frame_db.max() - 30.0)
    if not voiced.any():
        return -240.0
    return round(10.0 * math.log10(float(np.mean(rms[voiced] ** 2)) + 1e-24), 2)


def normalize_gain_db(x, rate, cap_peak=True):
    """Gain in dB that brings the voiced part to TARGET_VOICED_DB.

    With `cap_peak` (the default) the gain also stops short of a peak above NORMALIZE_PEAK. Turn it off when a peak
    limiter will follow: one loud pop then no longer decides how loud the speech can be.
    """
    m = to_mono(x)
    peak = float(np.max(np.abs(m))) if len(m) else 0.0
    # The voiced set depends on the level (frames near the silence floor join or leave), so refine a few times.
    gain = 0.0
    for _ in range(4):
        level = voiced_rms_db(apply_gain(m, gain), rate)
        if level < -200:
            break
        gain += TARGET_VOICED_DB - level
    if cap_peak and peak > 0:
        gain = min(gain, 20.0 * math.log10(NORMALIZE_PEAK / peak))
    return round(gain, 2)


def apply_gain(x, gain_db):
    """Multiply by a gain in dB, clipped to full scale. Zero dB returns the samples unchanged."""
    x = np.asarray(x, dtype=np.float32)
    if not gain_db:
        return x
    return np.clip(x * np.float32(10.0 ** (float(gain_db) / 20.0)), -1.0, 1.0).astype(np.float32)


def script_lines(text):
    """Script text -> prompts for script mode: one prompt per non-empty line, whitespace trimmed."""
    return [line.strip() for line in str(text).splitlines() if line.strip()]


@dataclass
class Issue:
    text: str
    blocks: bool
    code: str = ''


def take_warnings(stats, flags=(), purpose=None):
    """Warnings for a measured take, by the length rules of its purpose (a Reference's if none is given). Items with
    blocks=True stop Keep."""
    seconds = stats['seconds']
    rules = purpose or PURPOSES[DEFAULT_PURPOSE]
    items = []
    length = {'seconds': f'{seconds:.1f}', 'low': f'{rules.min_seconds:g}', 'high': f'{rules.max_seconds:g}',
              'start': f'{rules.best_from:g}', 'end': f'{rules.best_to:g}'}
    if seconds < rules.min_seconds:
        key = rules.key
        items.append(Issue(tr('Too short ({seconds} s; {low} s minimum): cannot be kept as a sentence' if key == 'sentence'
                              else 'Too short ({seconds} s; {low} s minimum): cannot be kept as an audition'
                              if key == 'audition' else
                              'Too short ({seconds} s; {low} s minimum): cannot be kept as a reference').format(**length),
                           True, 'short'))
    if seconds > rules.max_seconds:
        items.append(Issue(tr('Too long ({seconds} s; {high} s maximum): cannot be kept').format(**length), True, 'long'))
    elif seconds > rules.best_to:
        items.append(Issue(tr('Long ({seconds} s): fine up to {high} s, {start} to {end} s works best').format(
            **length), False, 'target'))
    if stats['rms_dbfs'] < SILENT_DB:
        items.append(Issue(tr('Silent: cannot be kept'), True, 'silent'))
    elif stats['rms_dbfs'] < QUIET_DB:
        items.append(Issue(tr('Quiet ({rms} dBFS RMS): advisory').format(rms=f"{stats['rms_dbfs']:.0f}"), False, 'quiet'))
    if stats.get('clipped') or stats.get('recording_clipped'):
        items.append(Issue(tr('Clipped: some samples reach full scale; consider re-recording'), False, 'clipped'))
    if stats.get('silence_fraction', 0) > MOSTLY_SILENT:
        items.append(Issue(tr('Mostly silence'), False, 'mostly_silent'))
    if 'interrupted' in flags:
        items.append(Issue(tr('Interrupted: the device stopped during this take'), False, 'interrupted'))
    if 'dropouts' in flags:
        items.append(Issue(tr('Dropouts: the device lost some audio during this take; listen for gaps'), False, 'dropouts'))
    return items


def keep_problems(meta, warnings):
    """Reasons a take cannot be kept yet. An empty list means it can be kept."""
    problems = []
    text = str(meta.get('transcript') or '').strip()
    if not (TRANSCRIPT_MIN <= len(text) <= TRANSCRIPT_MAX):
        problems.append(tr('The transcript must be {low} to {high} characters.').format(low=TRANSCRIPT_MIN,
                                                                                     high=TRANSCRIPT_MAX))
    if not str(meta.get('origin') or '').strip():
        problems.append(tr('Enter where the recording came from (origin).'))
    if not str(meta.get('allowed_use') or '').strip():
        problems.append(tr('Enter what the voice may be used for (allowed use).'))
    if meta.get('consent_confirmed') is not True:
        problems.append(tr('Tick the permission box: you have the right to use this voice for the purpose you entered.'))
    problems.extend(w.text for w in warnings if w.blocks)
    return problems
