"""Recording a take again from a point in it: what is kept of the take, what is heard before the new recording takes over, and
how the two are put together. Plain functions on samples and edit lists; recorder/session/punch.py runs them.

The new take's original is the old original up to the point, then the new recording from a little before it took over. That
little (the lead) is cut out again by an ordinary cut in the recipe. So a clip is still made from one original and one recipe,
as every clip is; the join gets the crossfade, the zero crossing and the Check joins of any other cut; and if the first word
came early, it is still there, under the cut.
"""
import numpy as np

from .. import audio_core as ac

LEAD_SECONDS = 1.0              # how much of the new recording from before it took over is kept, under the cut
EDGE_SECONDS = 0.003            # the sound played before the new recording starts and stops over this long, without a click
OUTLINE_SECONDS = 0.02          # the finest column of the outline drawn of what is kept
OUTLINE_COLUMNS = 6000          # and the most of them


def edits_before(edits, at):
    """The edits of a recipe that lie before `at`, for the part of the take that is kept. A cut, a silence or a gain that
    goes on past it ends there; a fade that does is left out, since half of a fade is a different fade."""
    kept = []
    for edit in edits:
        start, end = float(edit['start_seconds']), float(edit['end_seconds'])
        if end > at:
            if edit.get('op', 'cut') == 'fade' or at - start < ac.MIN_SELECTION_SECONDS:
                continue
            edit = {**edit, 'end_seconds': round(at, 4)}
        kept.append(dict(edit))
    return kept


def heard_before(mono, rate, edits, fade_ms=ac.DEFAULT_FADE_MS, gain_db=0.0):
    """What is kept of the take as it sounds: the mono samples up to the point with its cuts made, and its level. Cleaning and
    filters are left out: they take time on a long take, and this is only to read on from. Empty when the cuts leave nothing."""
    try:
        heard = ac.render(mono, rate, edits, fade_ms)
    except ValueError:
        return np.zeros(0, dtype=np.float32)
    return np.clip(heard * 10.0 ** (gain_db / 20.0), -1.0, 1.0).astype(np.float32) if gain_db else heard


def roll_of(heard, rate, seconds):
    """The last `seconds` of what is kept, to be played before the new recording takes over."""
    roll = np.array(heard[-max(int(seconds * rate), 1):], dtype=np.float32)
    edge = min(int(EDGE_SECONDS * rate), len(roll) // 2)
    if edge:
        ramp = np.linspace(0.0, 1.0, edge, endpoint=False, dtype=np.float32)
        roll[:edge] *= ramp
        roll[-edge:] *= ramp[::-1]
    return roll


def outline_of(heard, rate):
    """What is kept as rows of (end second, lowest, highest), as a capture gives what it is recording."""
    step = max(int(rate * OUTLINE_SECONDS), -(-len(heard) // OUTLINE_COLUMNS), 1)
    starts = np.arange(0, len(heard), step)
    if not len(starts):
        return np.zeros((0, 3), dtype=np.float32)
    ends = np.minimum(starts + step, len(heard)) / rate
    return np.column_stack([ends, np.minimum.reduceat(heard, starts), np.maximum.reduceat(heard, starts)]).astype(np.float32)


def put_together(before, after):
    """One recording after the other. When one is mono and the other is not, the mono one is put on every channel, which
    changes nothing in it."""
    before, after = np.asarray(before, dtype=np.float32), np.asarray(after, dtype=np.float32)
    channels = max(1 if part.ndim == 1 else part.shape[1] for part in (before, after))
    if channels > 1:
        before, after = (np.repeat(part.reshape(-1, 1), channels, axis=1) if part.ndim == 1 or part.shape[1] == 1 else part
                         for part in (before, after))
    return np.concatenate([before, after])


def join_edit(at, lead):
    """The cut that hides the lead. `punch` marks it as the place where a new recording begins."""
    return {'op': 'cut', 'region': 'middle', 'start_seconds': round(at, 4), 'end_seconds': round(at + lead, 4), 'punch': True}


def joins_between(edits, first, last):
    """The joins that lie between two moments of a take, for a part of it that starts at `first`: a part of a split take
    starts from the original, and without them what they hide would be heard."""
    found = []
    for edit in edits:
        start, end = max(float(edit['start_seconds']), first), min(float(edit['end_seconds']), last)
        if edit.get('punch') is True and end - start >= ac.MIN_SELECTION_SECONDS and end - start < last - first:
            found.append(join_edit(start - first, end - start))
    return found
