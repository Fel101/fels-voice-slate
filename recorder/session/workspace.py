"""The workspace: speakers, the takes of the session, the take being edited, and keeping or discarding it.

Takes are kept by output folder and speaker for the whole session, so switching speakers or folders never loses a
take that could not be written to disk. The take being edited holds its own text fields (`take.meta`): the window
writes them as they are typed, so nothing arriving later (a draft transcript, say) can overwrite what was entered.
"""
import datetime as dt
from collections import namedtuple
from pathlib import Path

import numpy as np

from .. import audio_core as ac
from .. import settings
from ..core import analysis, reading
from ..core import punch as core_punch
from ..core.edits import History, words_key
from ..i18n import tr
from ..store import ADULT_STATEMENTS, STATEMENTS, Importing, Library, Take, clean_markers, now_iso, out_of_reach, untick

Step = namedtuple('Step', 'key label done detail')           # a rule that must be met before Keep
Advice = namedtuple('Advice', 'key text')                     # something worth knowing that does not block Keep
Readiness = namedtuple('Readiness', 'steps ready advice')

META_FIELDS = ('transcript', 'origin', 'allowed_use', 'source_url', 'consent_confirmed', 'notes', 'label', 'purpose',
               *ADULT_STATEMENTS)
STATED_FIELDS = ('origin', 'allowed_use')                     # what the ticks are statements about
KEPT_THROUGH_A_SPLIT = ('interrupted', 'dropouts')            # facts about the recording, which each part shares


def kept_total(takes):
    """(how many of `takes` are kept, how long their kept clips are in seconds), as their sidecars say: no audio is read. A
    clip whose permission was withdrawn is not one to count on."""
    kept = [take for take in takes if take.kept and not take.withdrawn]
    return len(kept), sum(take.kept_seconds or 0.0 for take in kept)


def length_total(takes):
    """(how many takes, how long their clips are in seconds), each as it is now, from what the takes hold: no audio is
    read."""
    return len(takes), sum(take.clip_seconds for take in takes)


def reading_of(take):
    """How the take compares with the script line it was read from, or None when there is nothing to compare: no script
    line, no draft yet, or a draft of the clip as it was before the latest cuts."""
    line, heard = take.meta.get('script_line'), str(take.meta.get('draft_text') or '')
    if not line or not heard.strip() or take.meta.get('draft_heard') != words_key(take.history):
        return None
    return reading.compare(line, heard)


class Workspace:
    def __init__(self, bus, library, settings_file=None, is_recording=lambda: False):
        self.bus = bus
        self.lib = library
        self.settings_file = settings_file
        self.is_recording = is_recording
        self.speakers = []              # [(slug, name)], sorted by name
        self.speaker = None             # slug of the selected speaker
        self.takes = []                 # the selected speaker's takes in this folder, newest first
        self._current = None
        self.purpose = ac.purpose_of(settings.load(settings_file).get('purpose'))     # what new takes are for
        self.closing = False
        self.on_take_added = None       # called with each new take, once it is listed (the session asks for a draft)
        self._session_takes = {}        # (resolved folder, slug) -> that scope's takes
        self._scope = None
        self.root_problem = out_of_reach(self.lib.root)     # why the output folder cannot be used, or None

    @property
    def current(self):
        """The take in front. Its audio stays in memory while it is."""
        return self._current

    @current.setter
    def current(self, take):
        if self._current is not None:
            self._current.in_use = False
        self._current = take
        if take is not None:
            take.in_use = True

    # ---- the output folder --------------------------------------------------------------------------------------------

    def check_root(self):
        """Look again at whether the output folder can be used. Returns why not, or None. Nothing is made or changed, and the
        folder in the settings stays the person's choice: a library is never started somewhere else instead."""
        problem = out_of_reach(self.lib.root)
        if problem != self.root_problem:
            self.root_problem = problem
            self.bus.notify('folder')
        return problem

    def retry_root(self):
        """Try again: the drive may have been connected, or the file in the way moved. Returns True when it can be used."""
        if self.check_root() is not None:
            self.bus.status(tr('The recordings folder still cannot be reached: {folder}').format(folder=self.lib.root))
            return False
        self.refresh_speakers()
        self._speaker_changed()
        self.bus.status('The recordings folder can be reached again.')
        return True

    def out_of_reach_text(self, first=None):
        """What the person is told about an output folder that cannot be reached: `first`, or which folder it is; why; that
        the recordings in it are not lost; and what to do. In the person's language, as it is built from values."""
        problem = self.root_problem
        if problem is None:
            return ''
        if problem.kind == 'drive':
            why = tr('{place} is not there. The drive, memory stick or network place it is on may not be connected.')
            do = tr('Connect it and try again, or choose another output folder in Settings.')
        elif problem.kind == 'file':
            why = tr('There is a file at {place}, where a folder has to be.')
            do = tr('Move or rename that file and try again, or choose another output folder in Settings.')
        else:
            why = tr('Windows says: {detail}')
            do = tr('Check the folder in File Explorer and try again, or choose another output folder in Settings.')
        lost = tr('Your recordings are not lost: nothing in the folder has been changed, and its takes show again once it can '
                  'be reached.')
        return '\n\n'.join([first or str(self.lib.root), f'{why.format(place=problem.place, detail=problem.detail)} {lost}', do])

    def _refused(self, first, **fields):
        """The text of a message about something that could not be done, because the folder cannot be reached. `first` is
        translated and given the folder and `fields`."""
        return self.out_of_reach_text(tr(first).format(folder=self.lib.root, **fields))

    def _say_out_of_reach(self):
        if self.root_problem is not None:
            self.bus.status(tr('Your recordings folder cannot be reached: {folder}').format(folder=self.lib.root))

    # ---- speakers -----------------------------------------------------------------------------------------------------

    def refresh_speakers(self, select=None):
        data = self.lib.speakers() if self.root_problem is None else {}
        self.speakers = sorted(((slug, v['name']) for slug, v in data.items()), key=lambda item: item[1])
        slugs = [slug for slug, _ in self.speakers]
        if select in slugs:
            self.speaker = select
        elif self.speaker not in slugs:
            self.speaker = slugs[0] if slugs else None
        self.bus.notify('speakers')

    def name_of(self, slug):
        return dict(self.speakers).get(slug, '')

    def select_speaker(self, slug):
        """Switch speaker. Refused while recording, so each recording keeps the speaker and folder it started with."""
        if self.is_recording():
            self.bus.status('Stop the recording before changing the speaker.')
            self.bus.notify('speakers')
            return False
        self.speaker = slug
        self._speaker_changed()
        return True

    def add_speaker(self, name):
        """Register a speaker by name and select them. Returns the speaker's folder name. Raises ValueError, with what to do,
        if the name is blank or the output folder cannot be reached."""
        if self.check_root() is not None:
            raise ValueError(self._refused('Your recordings folder cannot be reached, so the speaker cannot be added: '
                                           '{folder}'))
        slug = self.lib.add_speaker(name)
        self.refresh_speakers(select=slug)
        self._speaker_changed()
        return slug

    def rename_speaker(self, slug, name):
        """Show a speaker under another name. Their folder and their clips are not touched. Raises ValueError."""
        self.lib.rename_speaker(slug, name)
        self.refresh_speakers(select=self.speaker)

    def ensure_speaker(self):
        return self.add_speaker('My voice')

    def delete_speaker(self, slug, permanent=False):
        """Remove a speaker, their clips and their release: to the Recycle Bin, or for good when `permanent`. Raises
        TrashUnavailable, with nothing removed, or ValueError when audio of theirs is only in memory."""
        if self.is_recording():
            raise ValueError(tr('Stop the recording before deleting a speaker.'))
        scope = (self.lib.root.resolve(), slug)
        takes = self.takes if self._scope == scope else self._session_takes.get(scope, [])
        if any(take.unsaved for take in takes):
            raise ValueError(tr('A take of this speaker is only in memory. Keep or discard it first.'))
        self.lib.delete_speaker(slug, permanent)
        self._session_takes.pop(scope, None)
        if self.speaker == slug:
            self.takes, self._scope, self.speaker, self.current = [], None, None, None
        self.refresh_speakers()
        self._speaker_changed()

    def set_purpose(self, key):
        """Choose what new takes are for. The takes that exist keep theirs."""
        self.purpose = ac.purpose_of(key)
        settings.update({'purpose': self.purpose.key}, self.settings_file)
        self.bus.notify('settings')

    def _speaker_changed(self):
        self.load_speaker_takes()
        self.bus.notify('takes')
        if not any(self.open_take(take) for take in self.takes):
            self.bus.notify('current')

    def has_unsaved_takes(self):
        return any(take.unsaved for takes in [self.takes, *self._session_takes.values()] for take in takes)

    def set_root(self, path, moved=False):
        """Use another output folder. Refused while recording. `moved` says the recordings went there from the one in use, so
        no take held here points at a file that is still there."""
        if self.is_recording():
            self.bus.status('Stop the recording before changing the output folder.')
            return False
        if moved:
            self._session_takes.pop((self.lib.root.resolve(), self.speaker), None)
            self._session_takes = {scope: takes for scope, takes in self._session_takes.items()
                                   if scope[0] != self.lib.root.resolve()}
            self.takes, self._scope, self.current = [], None, None
        self.lib = Library(path, trash=self.lib.trash)
        settings.update({'root': str(path)}, self.settings_file)
        self.check_root()
        self.refresh_speakers()
        self._speaker_changed()
        self._say_out_of_reach()
        self.bus.notify('settings')
        return True

    # ---- the take list ------------------------------------------------------------------------------------------------

    @staticmethod
    def _identity(take):
        path = take.master_path or (take.device.get('file') if take.device.get('legacy_pending') else None)
        return Path(path).resolve() if path else (take.id, take.created)

    def _remember_takes(self):
        """Retain every speaker's session state, including originals that could not be written."""
        if self._scope is not None:
            self._session_takes[self._scope] = self.takes

    def load_speaker_takes(self):
        """The selected speaker's takes: those held in memory this session plus those on disk, newest first."""
        self._remember_takes()
        self.current = None
        slug = self.speaker
        if not slug:
            self.takes, self._scope = [], None
            return
        self._scope = (self.lib.root.resolve(), slug)
        in_memory = self._session_takes.get(self._scope, [])
        known = {self._identity(t) for t in in_memory}
        extra = [t for t in self.lib.load_takes(slug, recover=not self.is_recording()) if self._identity(t) not in known]
        self.takes = sorted(in_memory + extra, key=lambda t: t.created, reverse=True)
        self._remember_takes()
        notes = []
        if self.lib.recovered:
            count = self.lib.recovered
            notes.append(tr('Recovered {count} recording cut short when the program stopped.' if count == 1 else
                            'Recovered {count} recordings cut short when the program stopped.').format(count=count))
        if self.lib.skipped:
            detail = '; '.join(f'{name}: {reason}' for name, reason in self.lib.skipped)
            notes.append(tr('{count} saved clip(s) not loaded. Their files were not changed. {detail}').format(
                count=len(self.lib.skipped), detail=detail))
        unusable = [t.autosave_problem for t in extra if t.autosave_problem]
        if unusable:
            notes.append(tr('The saved changes of {count} take(s) could not be used, so they show as recorded. The files were '
                            'not changed. {detail}').format(count=len(unusable), detail='; '.join(unusable)))
        restored = sum(1 for t in extra if t.restored)
        if restored:
            notes.append(tr('Picked up your saved edits and text on {count} take.' if restored == 1 else
                            'Picked up your saved edits and text on {count} takes.').format(count=restored))
        if notes:
            self.bus.status(' '.join(notes))

    def add_take(self, samples, rate, source, device, flags=(), script_line=None, markers=()):
        """A finished capture becomes a take: its original goes to the masters folder, then it is listed and opened.
        `markers` are the moments marked while it was recorded, in seconds from its start."""
        samples = np.asarray(samples, dtype=np.float32)
        if samples.size == 0:
            self.bus.notice('warning', 'Nothing captured',
                            'No audio arrived. For system audio, check the device and that something is playing.')
            return None
        limit = int(self.purpose.record_limit * rate)
        if len(samples) > limit:
            samples = samples[:limit]
        slug = self.speaker
        take = Take(source=source, samples=samples, rate=int(rate), device=device, flags=list(flags),
                    speaker=slug, unsaved=True,
                    meta={'transcript': script_line or '', 'purpose': self.purpose.key,
                          'transcript_status': 'read_from_script' if script_line else 'typed',
                          'origin': '', 'allowed_use': '', 'consent_confirmed': False, 'source_url': '',
                          'notes': '', 'script_line': script_line, **dict.fromkeys(ADULT_STATEMENTS, False)})
        take.meta['markers'] = clean_markers(markers, take.seconds)
        return self._list_new(take, slug, lambda: take.meta.update(self.lib.speaker_defaults(slug)))

    def add_joined(self, earlier, at, rate, source, device, flags=(), before=None, after=None, lead=0.0, edits=(), markers=()):
        """A take recorded again from a point in it (punch.py) becomes a new take: `before`, the samples of `earlier` up to
        `at` seconds, and `after`, what was recorded, whose first `lead` seconds are cut out by the recipe. Its processing,
        text and markers come along, but no tick: those are given for a clip that has been heard. `earlier` is not changed."""
        take = Take(source=source, samples=core_punch.put_together(before, after), rate=int(rate), device=device,
                    flags=[flag for flag in earlier.flags if flag in KEPT_THROUGH_A_SPLIT and flag not in flags]
                    + [*flags, 'punched'], speaker=earlier.speaker, unsaved=True)
        text = str(earlier.meta.get('transcript') or '')
        if text.strip() == str(earlier.meta.get('draft_text') or '').strip():
            text = ''                                   # the recognizer's guess at the old reading: this one gets its own
        take.meta.update({key: earlier.meta.get(key) or '' for key in ('origin', 'allowed_use', 'source_url', 'notes', 'label')},
                         transcript=text, transcript_status=earlier.meta['transcript_status'] if text else 'typed',
                         script_line=earlier.meta.get('script_line'), purpose=earlier.purpose.key,
                         punched_from={'take': earlier.id, 'at_seconds': round(at, 3)},
                         markers=clean_markers([m for m in earlier.meta.get('markers') or () if m < at] + list(markers),
                                               take.seconds))
        joins = [core_punch.join_edit(at, lead)] if lead >= ac.MIN_SELECTION_SECONDS else []
        take.history = History([*edits, *joins], seconds=take.seconds, chain=earlier.history.chain,
                               fade_ms=earlier.history.fade_ms)
        take.needs_transcript_review = bool(text.strip()) and take.history.words_changed
        return self._list_new(take, earlier.speaker or self.speaker)

    def _list_new(self, take, slug, first=None):
        """List a finished recording, write its original, and open it. `first` is done before the original is written."""
        self.takes.insert(0, take)      # own the audio before any registry read, disk write, or window update can fail
        try:
            if first is not None:
                first()
            self.lib.save_master(slug, take)
        except (OSError, RuntimeError) as e:    # a full disk or a locked folder: keep the take in memory
            # Keep writes the original once the problem is fixed, so the take is not lost.
            take.unsaved = True
            take.save_error = str(e)
        if take.history.edits:                      # it is only right with the recipe it starts with, so that is saved now
            try:
                saved = self.lib.autosave(take)
            except (OSError, ValueError):
                saved = False
            if not saved:                           # also when its original is still only in memory: the recipe follows it
                self.bus.notify('meta', take)
        self.bus.notify('takes')
        self.open_take(take)
        if not self.closing and self.on_take_added is not None:
            self.on_take_added(take)
        return take

    def import_file(self, path):
        """Copy a recording from anywhere into the speaker's folder as a take, all at once. Returns None, with a notice, on
        failure. Batch.import_files does the same a block at a time, for a long recording."""
        importing = self.start_import(path)
        if importing is None:
            return None
        try:
            importing.run()
        except Exception as e:                  # unreadable or unsupported file: say so, keep running
            importing.cancel()
            self.bus.notice('error', 'Could not import', f'{Path(path).name}: {e}')
            return None
        return self.finish_import(importing)

    def start_import(self, path):
        """Begin copying a recording in (store.Importing). None, with a notice, when it cannot begin."""
        if self.check_root() is not None:
            self.bus.notice('error', 'Could not import', self._refused(
                'Your recordings folder cannot be reached, so there is nowhere to put {name}: {folder}', name=Path(path).name))
            return None
        try:
            slug = self.speaker or self.ensure_speaker()
        except (OSError, ValueError) as e:
            self.bus.notice('error', 'Could not import', f'{Path(path).name}: {e}')
            return None
        return Importing(self.lib, slug, path, self.purpose.key)

    def finish_import(self, importing):
        """List and open the take of a finished import, and ask for its draft."""
        take, path = importing.take, importing.path
        self.takes.insert(0, take)
        self.bus.notify('takes')
        self.open_take(take)
        self.bus.status(tr('Imported {file}. Edit it, then Keep.').format(file=Path(path).name))
        if self.on_take_added is not None:
            self.on_take_added(take)
        return take

    def open_take(self, take):
        """Put a take in front. Returns False, with a notice, when its audio cannot be read: the file may have gone since the
        list was made."""
        try:
            take.samples
        except OSError as e:
            self.bus.notice('error', 'Could not open the take', str(e))
            return False
        self.current = take
        self.bus.notify('current')
        return True

    @staticmethod
    def state_of(take):
        return 'kept' if take.kept else 'not saved to disk' if take.unsaved else 'not kept'

    # ---- the take's text fields ---------------------------------------------------------------------------------------

    def set_meta(self, **fields):
        take = self.current
        if take is None:
            return
        changed, reworded, unticked = False, False, set()
        for key, value in fields.items():
            if key not in META_FIELDS:
                raise KeyError(key)
            value = bool(value) if key in STATEMENTS else ('' if value is None else str(value))
            if take.meta.get(key) != value:
                reworded = reworded or (key in STATED_FIELDS and take.meta.get(key, '').strip() != value.strip())
                take.meta[key] = value
                changed = True
                if key in STATEMENTS and not value:
                    unticked.add(key)
                if key == 'consent_confirmed':
                    take.meta['consent_confirmed_at'] = now_iso() if value else ''
                    take.meta.pop('consent_batch', None)        # this take's own statement, from here on
                    if not value:                               # the optional statements rest on the permission
                        take.meta.update(dict.fromkeys(ADULT_STATEMENTS, False))
        # Each tick is given for what is written there, so new words need it given again. That goes for the optional
        # statements too when they were ticked before the permission. One given together with the words is for them.
        stale = [key for key in STATEMENTS if reworded and take.meta.get(key) is True and key not in fields]
        if stale:
            untick(take.meta, stale)
            if 'consent_confirmed' in stale:
                self.bus.status('The permission applies to what is written there, so tick the box again for the new wording.')
            else:
                self.bus.status('The 18+ statements apply to what is written there, so tick them again for the new wording.')
        if take.kept and unticked & take.kept_statements:
            self._take_back(take, unticked & take.kept_statements)
        if changed:
            self.bus.notify('meta', take)

    def _take_back(self, take, statements):
        """The person has unticked statements of a kept clip. That does not wait for Keep, which needs the permission: the
        sidecar stops saying so now, and Voice Lab, the manifest and a dataset go by the sidecar."""
        take.taken_back |= statements
        try:
            self.lib.save_details(take)
        except (OSError, ValueError) as e:          # another program has the file open, say. Autosave tries again
            self.bus.status(tr('What you took back is not saved in the kept clip yet: {error}. It is tried again.').format(
                error=e))
            return
        if 'consent_confirmed' in statements:
            self.bus.status('Permission taken back. This clip is not sent, exported or copied until you tick the box and '
                            'update it. Copies already sent or saved stay as they are.')
        else:
            self.bus.status('Taken back in the kept clip too. Copies already sent or saved stay as they are.')

    def withdraw(self, take):
        """Take the permission off a take, open or not, and the 18+ statements that rest on it. In a kept clip's sidecar that
        is written at once. Raises OSError or ValueError when it cannot be: the take holds on to it, nothing is sent or
        exported meanwhile, and autosave tries again."""
        held = take.kept_statements if take.kept else frozenset()
        untick(take.meta)
        take.taken_back |= held
        try:
            if held:
                self.lib.save_details(take)
                if take.taken_back:
                    raise OSError(tr('{file} is not in its folder any more').format(file=Path(take.sidecar_path).name))
        finally:
            self.bus.notify('meta', take)

    def to_withdraw(self):
        """(takes, sidecars) that hold a permission of the speaker in front: the takes in the list, kept or not, and the
        sidecars of kept clips that are not in it."""
        takes = [take for take in self.takes if (take.kept and not take.withdrawn) or
                 any(take.meta.get(key) is True for key in STATEMENTS)]
        listed = {Path(take.sidecar_path).resolve() for take in self.takes if take.sidecar_path is not None}
        others = [path for path in self.lib.permitted(self.speaker) if path.resolve() not in listed] if self.speaker else []
        return takes, others

    def settle_taken_back(self, takes=None):
        """Before kept clips are sent or exported: True once the sidecars of these takes (every take held, when None) say
        what has been taken back. False when one cannot be written, and would still go out with the old statement."""
        if takes is None:
            self._remember_takes()
            takes = [take for held in self._session_takes.values() for take in held]
        for take in takes:
            if take.taken_back:
                try:
                    self.lib.save_details(take)
                except (OSError, ValueError):
                    pass
        return not any(take.taken_back for take in takes)

    def use_what_was_heard(self):
        """Replace the transcript of the open take with what the recognizer heard, when the speaker said something else."""
        take = self.current
        heard = str(take.meta.get('draft_text') or '').strip() if take is not None else ''
        if heard:
            self.set_meta(transcript=heard)

    def confirm_transcript(self):
        take = self.current
        if take is not None and take.needs_transcript_review:
            take.transcript_checked()
            self.bus.notify('meta', take)

    def readiness(self, derived=None):
        """The live "Ready to keep?" list for the current take. `derived` is its measurement, or None while measuring."""
        take = self.current
        if take is None:
            return Readiness([], False, [])
        meta = take.meta
        text = str(meta.get('transcript') or '').strip()
        steps = []
        rules = take.purpose
        length = f'Length {rules.min_seconds:g} to {rules.max_seconds:g} s'
        if derived is None or derived.stats is None:
            detail = 'measuring...' if derived is None else derived.error
            steps.append(Step('length', length, False, detail))
            steps.append(Step('audible', 'Not silent', False, detail))
        else:
            seconds, rms = derived.stats['seconds'], derived.stats['rms_dbfs']
            steps.append(Step('length', length, rules.min_seconds <= seconds <= rules.max_seconds, f'{seconds:.1f} s'))
            steps.append(Step('audible', 'Not silent', rms >= ac.SILENT_DB, f'{rms:.0f} dB'))
        steps.append(Step('transcript', f'Transcript {ac.TRANSCRIPT_MIN} to {ac.TRANSCRIPT_MAX} characters',
                          ac.TRANSCRIPT_MIN <= len(text) <= ac.TRANSCRIPT_MAX,
                          tr('{count} character' if len(text) == 1 else '{count} characters').format(count=len(text))))
        if take.history.words_changed:
            steps.append(Step('checked', 'Transcript matches the kept words', not take.needs_transcript_review,
                              'Read it against the edits, then confirm'))
        steps.append(Step('origin', 'Origin entered', bool(str(meta.get('origin') or '').strip()), ''))
        steps.append(Step('allowed_use', 'Allowed use entered', bool(str(meta.get('allowed_use') or '').strip()), ''))
        steps.append(Step('permission', 'Permission confirmed', meta.get('consent_confirmed') is True, ''))
        slug = take.speaker or self.speaker
        problem = self.lib.release_problem(slug) if slug else ''
        if problem:
            steps.append(Step('release', 'Release in date', False, problem))
        advice = self._advice(take, derived, text)
        state, date = self.lib.release_ends(slug) if slug else ('none', '')
        if state == 'soon':
            advice.append(Advice('release', tr('The release for this voice runs out on {date}.').format(date=date)))
        return Readiness(steps, all(s.done for s in steps), advice)

    @staticmethod
    def _advice(take, derived, text):
        advice = []
        if take.unsaved:
            advice.append(Advice('unsaved', tr('The original is only in memory. Keep writes it once the folder is '
                                               'writable.')))
        if take.changed:
            advice.append(Advice('changed', tr('Changed since it was kept. Your changes are saved, but the kept clip does '
                                               'not have them until you update it.')))
        if derived is not None and derived.stats is not None:
            advice.extend(Advice(issue.code, issue.text)
                          for issue in ac.take_warnings(derived.stats, take.flags, take.purpose) if not issue.blocks)
            speech = next((row for row in derived.report or [] if row.key == 'speech'), None)
            if speech is not None and speech.status != 'ok':
                advice.append(Advice('level', tr('Speech is at {value}; the target is {target} dB. Process has a Normalize '
                                                 'button.').format(value=speech.value, target=f'{ac.TARGET_VOICED_DB:.0f}')))
        draft = str(take.meta.get('draft_text') or '').strip()
        if draft and text == draft:
            advice.append(Advice('draft', tr('The transcript is an automatic draft. Listen to the clip and correct any '
                                             'wrong words.')))
        check = reading_of(take)
        if check is not None and reading.differences(check):
            count = reading.differences(check)
            advice.append(Advice('reading', tr('{count} place in the reading differs from the script. Listen before you keep '
                                               'this take.' if count == 1 else
                                               '{count} places in the reading differ from the script. Listen before you '
                                               'keep this take.').format(count=count)))
        if take.history.chain['denoise']['enabled']:
            advice.append(Advice('denoise', tr('Noise reduction is on. Listen to the result: the voice identity is not '
                                               'checked.')))
        return advice

    # ---- keeping and discarding ---------------------------------------------------------------------------------------

    @staticmethod
    def _transcript_status(take):
        text = take.meta['transcript'].strip()
        line = take.meta.get('script_line')
        if line is not None:
            return 'read_from_script' if text == line.strip() else 'edited'
        draft = str(take.meta.get('draft_text') or '').strip()
        if draft and text == draft:
            return 'asr_draft'
        saved = take.meta.get('saved_transcript')
        status = take.meta.get('transcript_status', 'typed')
        if saved is not None and text == saved.strip():
            return status
        return 'typed' if status == 'typed' else 'edited'          # a script line or a draft that was then changed

    def keep(self):
        """Write the current take's export and sidecar. Raises KeepBlocked, CleanError or OSError with the reason."""
        take = self.current
        if take is None:
            return None
        paths = self.keep_take(take)
        self.bus.notify('takes')
        self.bus.notify('meta')
        self.bus.status(tr('Kept. Saved to {path}').format(path=paths['export']))
        return paths

    def keep_take(self, take):
        """Write a take's export and sidecar. Raises KeepBlocked, CleanError or OSError with the reason."""
        take.meta['transcript_status'] = self._transcript_status(take)
        return self.lib.keep(take.speaker or self.speaker, take)

    def revert(self, take=None):
        """Put a kept take (the open one unless another is given) back as it was kept, dropping the changes made since.
        Raises OSError or ValueError, with the take as it was, when its sidecar cannot be used."""
        take = take or self.current
        if take is None or not take.kept:
            return False
        self.lib.revert(take)
        self.bus.notify('takes')
        self.open_take(take)
        self.bus.status('Back to the clip as it was kept.')
        return True

    # ---- splitting -----------------------------------------------------------------------------------------------------

    @staticmethod
    def split_ranges(take):
        """Where a take would be split: (first, end) sample ranges of the original, cut in the middle of its pauses."""
        rules = take.purpose
        return analysis.split_ranges(take.mono, take.rate, rules.best_from, rules.min_seconds, rules.max_seconds)

    def split_take(self, take=None):
        """Make a new take of each part of a long take, cut in the middle of its pauses. Returns the new takes, the first
        part first. The long take stays as it is, and its edits stay on it: each part starts from the original recording.
        Raises OSError when a part cannot be written, with the parts already made left in the list.
        """
        take = take or self.current
        ranges = self.split_ranges(take) if take is not None else []
        if len(ranges) < 2:
            return []
        parts = []
        try:
            for first, end in ranges:
                parts.append(self.split_part(take, first, end))
        finally:
            self.split_done(take, parts, len(ranges), stopped=len(parts) < len(ranges))
        return parts

    def split_part(self, take, first, end):
        """Make the part of `take` from sample `first` to `end` a take of its own, with its original written to disk, and
        list it. Its audio is let go of once it is written: it is read back when it is opened. Raises OSError, with nothing
        listed, when the original cannot be written."""
        started = dt.datetime.fromisoformat(take.created)
        words = take.meta.get('draft_words') or []
        begin, stop = first / take.rate, end / take.rate
        created = (started + dt.timedelta(seconds=begin)).isoformat(timespec='seconds')
        part = Take(source=take.source, samples=np.array(take.samples[first:end]), rate=take.rate, created=created,
                    device=dict(take.device), speaker=take.speaker, unsaved=True,
                    flags=[flag for flag in take.flags if flag in KEPT_THROUGH_A_SPLIT] + ['split'],
                    meta={'origin': take.meta.get('origin', ''), 'allowed_use': take.meta.get('allowed_use', ''),
                          'purpose': take.purpose.key,
                          'split_from': {'take': take.id, 'start_seconds': round(begin, 3), 'end_seconds': round(stop, 3)}})
        joins = core_punch.joins_between(take.history.edits, begin, stop)
        if joins:                                   # what a join hides is not part of the reading
            part.history = History(joins, seconds=part.seconds, fade_ms=take.history.fade_ms)
        part.meta['markers'] = clean_markers([moment - begin for moment in take.meta.get('markers') or ()
                                              if begin <= moment < stop], part.seconds)
        heard = reading.words_between(words, begin, stop)
        if heard:
            part.meta.update(transcript=heard, draft_text=heard, transcript_status='asr_draft',
                             draft_heard=words_key(part.history),
                             draft_words=[(word, round(a - begin, 3), round(b - begin, 3)) for word, a, b in words
                                          if begin <= (a + b) / 2 < stop])
            part.draft_key = words_key(part.history)
        self.lib.save_master(take.speaker or self.speaker, part)
        self.lib.autosave(part)
        if part.can_let_go:
            part.let_go()
        self.takes.append(part)
        return part

    def split_done(self, take, parts, total, stopped=False):
        """Show the parts of a split (split_part), the first one in front, and ask for a draft of each part the long take's
        draft had no words for. `total` is how many parts there were to be."""
        self.takes.sort(key=lambda t: t.created, reverse=True)
        self._remember_takes()
        self.bus.notify('takes')
        if not parts:
            self.bus.status(tr('The take was not split.'))
            return
        self.open_take(parts[0])
        for part in parts:
            if not part.meta['transcript'] and self.on_take_added is not None and not self.closing:
                self.on_take_added(part)
        if stopped or len(parts) < total:
            self.bus.status(tr('Stopped after {count} of {total} parts. The parts made are in the list, and the long take is '
                               'still there.').format(count=len(parts), total=total))
        else:
            self.bus.status(tr('Split into {count} takes. The long take is still there: discard it once you have what you '
                               'want.').format(count=len(parts)))

    def move_take(self, slug, take=None):
        """File a take (the open one unless another is given) under another speaker. Returns the old files that could
        not be removed, or None if nothing was moved. Raises ValueError or OSError, with the take where it was.

        The take keeps its edits, text and undo history, but one that is not kept leaves its ticks behind (Library.move_take).
        It leaves this speaker's list and joins the other's, and if it
        was the open take, the next one in the list opens.
        """
        take = take or self.current
        if take is None:
            return None
        if self.is_recording():
            self.bus.status('Stop the recording before moving a take.')
            return None
        index = self.takes.index(take) if take in self.takes else 0
        before, ticked = take.speaker, not take.kept and any(take.meta.get(key) is True for key in STATEMENTS)
        left = self.lib.move_take(take, slug)
        if take in self.takes:
            self.takes.remove(take)
        there = self._session_takes.setdefault((self.lib.root.resolve(), slug), [])
        there.append(take)
        there.sort(key=lambda t: t.created, reverse=True)
        self._remember_takes()
        was_open = self.current is take
        if was_open:
            self.current = self.takes[min(index, len(self.takes) - 1)] if self.takes else None
        name = self.name_of(slug) or slug
        self.bus.notify('takes')
        if was_open:
            self.bus.notify('current')
        if take.changed:
            self.bus.notify('meta', take)           # its autosave file stayed behind: it is written again in the new place
        text = tr('Moved to {speaker}.').format(speaker=name) if not left else \
            tr('Moved to {speaker}, but these old files could not be removed: {files}.').format(
                speaker=name, files=', '.join(p.name for p in left))
        if ticked:
            text += ' ' + tr('What you had ticked was for {before}, so tick it again for {speaker}.').format(
                before=self.name_of(before) or before, speaker=name)
        self.bus.status(text)
        return left

    def discard(self, permanent=False):
        """Move the current take's files to the Recycle Bin (or delete them) and drop it. Raises TrashUnavailable."""
        take = self.current
        if take is None:
            return False
        self.discard_take(take, permanent)
        self.bus.status('Take deleted.' if permanent else 'Take moved to the Recycle Bin.')
        return True

    def discard_take(self, take, permanent=False):
        """Move a take's files to the Recycle Bin (or delete them) and drop it. Raises TrashUnavailable."""
        self.lib.discard(take, permanent=permanent)
        take.draft_request = None       # a draft still waiting for it is dropped, not made
        if take in self.takes:
            self.takes.remove(take)
        was_open = take is self.current
        if was_open:
            self.current = None
        self.bus.notify('takes')
        if was_open:
            self.bus.notify('current')

    def close(self):
        """Write every original that is still only in memory, in every folder and for every speaker.

        Returns the failures as text; an empty list means nothing is left only in memory.
        """
        self._remember_takes()
        failures = []
        for (root, slug), takes in self._session_takes.items():
            library = self.lib if self.lib.root.resolve() == root else Library(root, trash=self.lib.trash)
            for take in takes:
                if not take.unsaved:
                    continue
                try:
                    library.save_master(slug, take)
                except (OSError, RuntimeError) as e:
                    take.save_error = str(e)
                    failures.append(f'{slug}: {e}')
        self.bus.notify('takes')
        return failures
