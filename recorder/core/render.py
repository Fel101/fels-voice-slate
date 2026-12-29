"""The render pipeline: master samples plus a recipe -> the clip, with a stage cache, and the maps between time bases.

Stages, in order: silence, fades and region gain on the master timeline; the cuts and their joins; high-pass and hum
notch; noise cleaning; gain and the limiter; then, for the export, resampling to the rate the clip is kept at. Each stage
is cached by what decides it, so moving the level slider does not run FFmpeg again.
"""
import json
import threading
from collections import OrderedDict

import numpy as np

from .. import audio_core as ac
from . import chain as chain_mod
from ..i18n import tr

EDGE_RAMP_SECONDS = 0.003        # silence and region gain meet the surrounding audio over this long, outside the region


# ---- region operations ----------------------------------------------------------------------------------------------

def _smoothstep(count):
    t = (np.arange(count, dtype=np.float64) + 1.0) / (count + 1.0)
    return 0.5 - 0.5 * np.cos(np.pi * t)


def region_envelope(n, rate, edits):
    """The gain curve (length n) of the silence, fade and gain operations, or None when there are none."""
    ops = [e for e in edits or [] if e.get('op') in ('silence', 'fade', 'gain')]
    if not ops:
        return None
    env = np.ones(n, dtype=np.float64)
    ramp = max(0, int(round(EDGE_RAMP_SECONDS * rate)))
    smooth = _smoothstep(ramp) if ramp else None
    for e in ops:
        a = min(max(int(round(float(e['start_seconds']) * rate)), 0), n)
        b = min(max(int(round(float(e['end_seconds']) * rate)), 0), n)
        if b <= a:
            continue
        if e['op'] == 'fade':
            t = np.arange(b - a, dtype=np.float64) / max(b - a - 1, 1)
            curve = 0.5 - 0.5 * np.cos(np.pi * t)            # 0 -> 1
            env[a:b] *= curve if e['direction'] == 'in' else curve[::-1]
            continue
        level = 0.0 if e['op'] == 'silence' else 10.0 ** (float(e['gain_db']) / 20.0)
        env[a:b] *= level
        if smooth is not None:
            lo = max(0, a - ramp)
            if a > lo:
                env[lo:a] *= 1.0 + (level - 1.0) * smooth[ramp - (a - lo):]
            hi = min(n, b + ramp)
            if hi > b:
                env[b:hi] *= 1.0 + (level - 1.0) * (1.0 - smooth[:hi - b])
    return env


def apply_regions(x, rate, edits):
    """Silence, fades and region gain applied to the samples. Returns the input itself when there are none."""
    x = np.asarray(x, dtype=np.float32)
    env = region_envelope(len(x), rate, edits)
    if env is None:
        return x
    env = env.astype(np.float32)
    return x * (env if x.ndim == 1 else env[:, None])


# ---- the pipeline ---------------------------------------------------------------------------------------------------

class RenderCache:
    """The most recent stage results. Keys say what decided each one, so a stale result is never returned. A long take
    makes large results, so their size is limited as well as their number."""

    def __init__(self, limit=12, max_bytes=512 << 20):
        self.limit = limit
        self.max_bytes = max_bytes
        self._items = OrderedDict()
        self._lock = threading.Lock()            # background jobs and the window both use it

    def get(self, key):
        with self._lock:
            value = self._items.get(key)
            if value is not None:
                self._items.move_to_end(key)
            return value

    def put(self, key, value):
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self.limit or (len(self._items) > 1 and self._bytes() > self.max_bytes):
                self._items.popitem(last=False)

    def _bytes(self):
        return sum(getattr(value, 'nbytes', 0) for value in self._items.values())

    def drop(self, ident):
        with self._lock:
            for key in [k for k in self._items if k[0] == ident]:
                del self._items[key]

    def __len__(self):
        return len(self._items)


def _edits_key(recipe):
    return json.dumps([recipe.edits, recipe.fade_ms], sort_keys=True)


def cut_stage(master, rate, recipe, cache=None, ident=None):
    """Regions and cuts: the clip at its own rate, mono, before any filter."""
    key = (ident, 'cuts', _edits_key(recipe))
    hit = cache.get(key) if cache is not None and ident is not None else None
    if hit is not None:
        return hit
    mono = ac.to_mono(master)
    shaped = apply_regions(mono, rate, recipe.edits)
    if any(e.get('op', 'cut') == 'cut' for e in recipe.edits):
        out = ac.render(shaped, rate, recipe.edits, recipe.fade_ms, snap_to=mono)
    else:
        out = shaped        # no cuts: nothing after this changes its input, so the recording's own mix is not copied
    if cache is not None and ident is not None:
        cache.put(key, out)
    return out


def before_level(master, rate, recipe, denoise=None, cache=None, ident=None):
    """Everything up to, but not including, gain and the limiter. This is what Normalize measures."""
    chain = recipe.chain
    cuts = cut_stage(master, rate, recipe, cache, ident)
    filters_key = (ident, 'filters', _edits_key(recipe), chain_mod.filter_key(chain))
    hit = cache.get(filters_key) if cache is not None and ident is not None else None
    if hit is not None:
        filtered = hit
    else:
        filtered = chain_mod.apply_filters(cuts, rate, chain)
        if cache is not None and ident is not None:
            cache.put(filters_key, filtered)
    if not chain['denoise']['enabled']:
        return filtered
    nf = chain['denoise']['nf']
    clean_key = (ident, 'denoise', _edits_key(recipe), chain_mod.filter_key(chain), nf)
    hit = cache.get(clean_key) if cache is not None and ident is not None else None
    if hit is not None:
        return hit
    if denoise is None:
        raise ValueError(tr('Noise cleaning is on but no cleaner is available'))
    cleaned = np.asarray(denoise(filtered, rate, nf), dtype=np.float32)
    if cache is not None and ident is not None:
        cache.put(clean_key, cleaned)
    return cleaned


def process(master, rate, recipe, denoise=None, cache=None, ident=None):
    """The finished clip at its own rate, mono. `recipe` has .edits, .chain and .fade_ms (a core.edits.History does)."""
    return chain_mod.apply_level(before_level(master, rate, recipe, denoise, cache, ident), rate, recipe.chain)


def finish(processed, rate, chain, export_rate=ac.EXPORT_RATE):
    """A processed clip as the export holds it: at `export_rate`, clipped to full scale. Resampling can lift a peak a little
    above the limiter's ceiling, so with the limiter on the resampled clip gets one more pass (a no-op when it is already
    under)."""
    out = ac.resample(processed, rate, export_rate)            # a new array, whatever the rates
    limiter = chain['limiter']
    if limiter['enabled']:
        out = chain_mod.limit(out, export_rate, limiter['ceiling_db'])
    return np.clip(out, -1.0, 1.0, out=out)


def export_samples(master, rate, recipe, denoise=None, cache=None, ident=None, export_rate=ac.EXPORT_RATE):
    """What the export WAV holds: mono, everything applied, at `export_rate`, clipped to full scale."""
    return finish(process(master, rate, recipe, denoise, cache, ident), rate, recipe.chain, export_rate)


def recorded_clipping(master, rate, recipe, mono=None):
    """How much of the recording behind the clip is at full scale, on its loudest channel, as the keep rules count it.

    Measuring the finished clip cannot tell: gain and the limiter bring clipped peaks down, and the clip then measures clean
    although the damage is still in it. Only what the clip leaves out (the cuts and the silenced parts) does not count.
    `mono` is the master's mono mix, when it is at hand. The recording is read a block at a time, without copies of it.
    """
    n = len(master)
    used = segments_of(master if mono is None else mono, rate, recipe.edits)
    for e in recipe.edits:
        if e.get('op') == 'silence':
            used = _without(used, int(round(e['start_seconds'] * rate)), int(round(e['end_seconds'] * rate)))
    flagged, near, count = False, 0, 0
    for a, b in used:
        for first in range(max(a, 0), min(b, n), ac.BLOCK):
            peak = np.abs(np.asarray(master[first:min(first + ac.BLOCK, b, n)], dtype=np.float32))
            peak = peak if peak.ndim == 1 else peak.max(axis=1)
            flagged = flagged or bool(peak.size and peak.max() >= ac.CLIP_FLAG)
            near += int(np.count_nonzero(peak >= ac.CLIP_LAB))
            count += len(peak)
    return {'recording_clipped': flagged, 'recording_clipped_fraction': round(near / count, 6) if count else 0.0}


def _without(ranges, a, b):
    """Sample ranges with [a, b) taken out of them."""
    if b <= a:
        return ranges
    out = []
    for first, end in ranges:
        if end <= a or first >= b:
            out.append((first, end))
            continue
        if first < a:
            out.append((first, a))
        if end > b:
            out.append((b, end))
    return out


# ---- master time and edited time ------------------------------------------------------------------------------------

def segments_of(master, rate, edits):
    """The kept stretches of the master as sample ranges, after snapping the cuts to zero crossings. Only the mono mix is
    read, so a caller that holds it (take.mono) passes that, and a stereo recording is not mixed again for each edit."""
    mono = ac.to_mono(master)
    return ac.kept_segments(ac.cut_ranges(edits, rate, len(mono), mono), len(mono))


def clip_parts(master, rate, recipe):
    """What the edited clip plays, one after another, as sample ranges of the master: the kept stretches, each ending where the
    next one starts to fade in. The maps below take these. A join overlaps its two sides, so the clip is shorter than its kept
    stretches put together, and times worked out from those would run early by a crossfade for every cut."""
    segments = segments_of(master, rate, recipe.edits)
    parts = []
    for segment, overlap in zip(segments, ac.join_overlaps(segments, rate, recipe.fade_ms)):
        while overlap:                          # more than one part, when the last is shorter than the crossfade
            a, b = parts.pop()
            left = max(b - a - overlap, 0)
            overlap -= b - a - left
            if left:
                parts.append((a, a + left))
        parts.append(segment)
    return parts


def edited_to_master(elapsed, segments, rate):
    """Map a time in the edited clip back to the master timeline. `segments` are the clip's parts (clip_parts)."""
    pos = 0.0
    for a, b in segments:
        length = (b - a) / rate
        if elapsed < pos + length:
            return a / rate + (elapsed - pos)
        pos += length
    return segments[-1][1] / rate if segments else 0.0


def word_to_master(start, end, segments, rate):
    """Map a word heard in the edited clip back to the master timeline, as (start, end) inside the kept part that holds its
    middle. A recognizer's times are rough, so an edge can fall just across a join. Mapped by itself it would land on the far
    side of the cut, and the word would have the cut inside it."""
    middle = (start + end) / 2
    first = last = begins = pos = 0.0
    for a, b in segments:
        first, last, begins = a / rate, b / rate, pos       # the kept part, and where it begins in the clip
        pos += (b - a) / rate
        if middle < pos:
            break
    return min(max(first + (start - begins), first), last), min(max(first + (end - begins), first), last)


def master_to_edited(master_seconds, segments, rate):
    """Map a time on the master timeline to the edited clip. A point inside a cut starts at the next kept part."""
    pos = 0.0
    for a, b in segments:
        start, end = a / rate, b / rate
        if master_seconds < start:
            return pos
        if master_seconds < end:
            return pos + (master_seconds - start)
        pos += end - start
    return pos


def join_positions(segments):
    """Sample offsets in the edited clip where a kept stretch gives way to the next, whose fade in starts there."""
    pos, joins = 0, []
    for a, b in segments[:-1]:
        pos += b - a
        joins.append(pos)
    return joins
