# Architecture

A map of the code for people who want to change it. Read [CONTRIBUTING.md](../CONTRIBUTING.md) for how to set up and send
a change, and [Clip format](clip-format.md) for what the program writes.

## The layers

```text
recorder/
  ui/            the PySide6 window: draws what the session says changed, and forwards what the person does
  session/       the controller. No toolkit. Session.tick() drives it, and a Bus tells the window what changed
  core/          pure functions on arrays, recipes and text: edits, chain, render, analysis, autofix, reading
  store.py       the files: speakers and their releases, originals, kept clips and their sidecars, the spool files of takes
                 being recorded, the autosave files of takes not kept yet, moving a take to another speaker, and moving a
                 whole output folder (Relocation). A take reads its audio only when it is asked for (_Resident)
  share.py       a copy of a kept clip as WAV, FLAC, MP3 or Ogg at another sample rate (SoundFile's libsndfile, no FFmpeg)
  handoff.py     checks kept clips and writes Voice Lab handoff files
  fels_suite.py  shared Fel's Studio code for the suite folder and inbox handoffs
  manifest.py    a list of the kept clips, as JSON Lines or CSV, for programs that read a whole set
  dataset.py     the kept clips gathered in one new folder, in four layouts (clips, LJSpeech, Hugging Face, Kaldi)
  audio_core.py  small pure helpers, the purposes, and the rules for what can be kept
  i18n.py        the window in other languages: tr() and the tables in resources/lang
  devices.py     the lists of microphones and outputs: each device once, as WASAPI names it, and a remembered name found again
  capture.py     microphone (sounddevice) and system audio (PyAudioWPatch), behind one interface
  audio_io.py    playback through a sounddevice output stream
  clean.py       noise reduction by running the user's own FFmpeg
  audio_import.py reading a recording to import: SoundFile for its own formats, the user's FFmpeg for the rest (M4A)
  transcript.py  draft transcripts by running a faster-whisper of the user's (asr_worker.py does the work); a session
                 keeps one worker running (Worker), so the model loads once
  asr_setup.py   setup-transcripts.bat: installs that faster-whisper (.venv-asr, requirements-asr.txt) and a model
                 (models/) when the person runs it and agrees, then fills in the settings. The one code path that goes
                 online, and the program never calls it by itself. It can use another Python than the program's, because
                 the recognizer's packages are built for fewer versions (PYTHONS). It only ever lists what the Python
                 launcher has: told to run a version it lacks, the launcher can download that version
  jobs.py        a small pool of worker threads
  settings.py    settings.json, and where the clips go by default
  __main__.py    starting up: --check, --shortcut, --setup-transcripts, and the window
  diagnostics.py what is installed (--check), and the zip of Export diagnostics, with names in it replaced
  launch.py      what a windowless start needs: a log file, one copy at a time, and an error window instead of a console
  shortcut.py    the icon in the program folder, on the desktop or in the Start menu (a Windows .lnk file made through the shell's own COM interfaces)
  hotkey.py      F9 while another program is in front: Windows' RegisterHotKey, heard in Qt's event loop
  store_app.py   what is different in the Microsoft Store's version: its own recognizer, and where a speech model goes
  resources/     the program's SVG icon, its PNG and ICO renders, and the language files
installer/       the Inno Setup script of the Windows installer, and the manifest of the Microsoft Store package
tools/           shoot.py draws the screenshots; synthetic.py makes test audio and a fake capture; make_icon.py draws the icon;
                 build_installer.py builds the installer and its SHA256SUMS; build_store.py builds the Microsoft Store package;
                 strings.py lists the text there is to translate;
                 release_notes.py and check_release_files.py are steps of the release workflow
tests/           the test suite
```

The dependencies point downward. `core/` and `session/` never import PySide6, so almost everything the program does is
tested without a display, a microphone or a speaker. The window is a thin view over the session.

## Shared suite code

`recorder/fels_suite.py` and `tests/suite_vectors.json` are verbatim copies from Voice Lab's `main` under the Fel's Studio
suite contract. Always update them by copying both files unchanged from Voice Lab. Slate's file handoffs use `suite_dir`,
`inbox_dir` and `inbox_write`. The test suite runs the shared vectors with the same runner as Voice Lab.

Voice Slate's SVG uses the Fel's Studio icon family's shared rounded tile and a lavender waveform. The window reads
the SVG, and `tools/make_icon.py` draws it at seven sizes for the ICO used by the Windows installer and shortcuts.

## A take and its recipe

A **take** (`store.Take`) holds the original samples, which are never changed, and a **recipe** (`core/edits.History`):
the list of operations (cut, silence, fade, region gain), the processing chain settings, and the join fade. Every change
to the recipe is one step in an undo history; Undo, Redo and "go back to step N" all move along it. Times in the recipe
are seconds on the original's timeline, so they survive undo and redo.

Because the original is written to disk the moment recording stops and the recipe is separate, editing is
non-destructive: **Keep** renders the recipe to a new file, and the sidecar stores the recipe, so a kept clip can be
opened again and its edits are still editable.

A take's **label** and **markers** are not part of the recipe. They say nothing about the sound, so they are left out of
what tells a kept take that it has changed (`store._work_of`), have no undo steps, and on a kept clip go straight into its
sidecar (`Library.save_details`), leaving the WAV and its SHA-256 alone. So does a **statement taken back** (the permission or
an 18+ one, unticked on a kept clip): `Workspace.set_meta` writes it at once, because everything that sends or exports a clip
goes by the sidecar, and `Take.taken_back` holds it for the autosave to try again when the file was in use. Withdraw permission
does the same for many takes (`Batch.withdraw`), and for a speaker's clips that are not in the list (`Library.withdraw_file`).
`Take.withdrawn` is what the window asks before it copies, drags or sends a clip. Statements only ever leave a sidecar this
way: Keep alone puts one in. Markers are seconds on the original's
timeline, like the recipe's times. While recording, `Capturing.markers` collects them from `Capture.elapsed`, which counts
the pre-roll, and `Workspace.add_take` gives them to the take.

## Rendering

`core/render.py` turns an original and a recipe into a clip, in a fixed order: mix to mono; silence, fades and region
gain; cuts and joins; high-pass and hum notch (`core/chain.py`); noise reduction (`clean.py`); gain and limiter; then
resampling to the rate of the take's purpose for export, and the limiter once more at that rate, because resampling can push a
peak over the ceiling (`render.finish`). Each stage is cached by what decides its output, so moving the level slider does not run
FFmpeg again.

The two sides of a join overlap by the join fade, so a clip is shorter than its kept stretches put together.
`audio_core.join_overlaps` says by how much, for the render and for `render.clip_parts`, which lists what the clip plays with each
stretch ending where the next one fades in. Everything that turns a time in the clip into one in the original, or back, takes
that list (`edited_to_master`, `master_to_edited`, `word_to_master`, `join_positions`), so a long row of cuts adds up to no error.

`clean.denoise` keeps the clip in step: afftdn holds the audio back and its output is only as long as its input, so the
delay is measured (once for each FFmpeg and sample rate, on a burst of noise) and taken out, and the input is padded so the
end of the clip gets through.

Playback, the Check tab, the transcript draft and Keep all use this one pipeline, so **what you hear and measure is what
Keep writes**. Clipping is the one thing the finished clip cannot show, because gain and the limiter hide it, so
`render.recorded_clipping` measures it on the original, on the loudest channel and leaving out what was cut or silenced.
`core/analysis.py` holds the measurements (peak pyramid for drawing, spectrogram, loudness, noise floor, hum, bandwidth,
silence) and `quality_report()` which builds the Check tab's rows.

## Auto analyze and Auto fix

`core/autofix.py` turns the measurements into a plan. `diagnose()` looks at the take as it is now, then works out a
sequence of steps (a rumble filter, a hum notch, noise reduction, trimming the ends, shortening long pauses, a level) in
the order that lets each one see the effect of the last. Each step is tried on a **copy of the recipe and rendered**, so
the plan is measured rather than guessed. It returns the findings in plain words, the operations and chain settings that
would fix them, and a before-and-after for each number that changes. It is a pure function of the recipe and a render
function, so it is tested on generated audio with known faults. The rules are conservative on purpose: noise reduction
can change a voice, so it is only used on a clearly noisy clip, set from that clip's own noise floor, and is kept only if
it measurably lowers the noise and `analysis.voice_loss_db` finds the voice still there (the speech above the noise goes up
even when the voice is taken along with the noise, so that measure cannot judge it alone); a clip is never shortened below
the shortest length its purpose can keep; and a second look at a fixed clip finds nothing more to do.

## Purposes

`audio_core.PURPOSES` holds a `Purpose` for each of Reference, Sentence and Audition: its length rules, the longest recording, and
the format it is kept in. A take's purpose is `take.meta['purpose']`, stamped from `Workspace.purpose` when the take is made, and
`take.purpose` and `take.export_rate` read it. Everything that judges a length or writes an export asks the take: `take_warnings`,
`Workspace.readiness`, `quality_report`, `autofix.diagnose`, `Library.keep`, and the drawing of the length guide. A recording stops at
`record_limit`, which is well past `max_seconds` on purpose, so that it never stops in the middle of a sentence. A sidecar with no
`purpose` is a Reference. A measurement depends on the purpose as well as the recipe, so caches are keyed by `measure.take_key`.

## A big library

`Take.samples` is a property, set after the class is defined, because a dataclass cannot have a field and a property of one name.
A take loaded from disk knows its length from `sf.info` and has no audio until something asks. `store._Resident` counts what is held,
in order of use, by weak reference so that a discarded take does not stay in it, and past 256 MB the oldest takes let go of their
audio and of what was worked out from it. The take in front (`in_use`) and a take whose original is not on disk (`unsaved`) never let
go. Another thread can let a take go at any moment, so code that reads `take.cache` for something made from the audio reads it once.

The list of takes (`ui/library.py`) is a `QListView` over a model, drawn by a delegate, so only the rows on screen cost anything.
`Measurements.thumbnail` works out the outline of a row in the background the first time it is drawn. The delegate stretches it
until its loudest sample fills the small picture, but not that of a take with nothing above -26 dBFS (`OUTLINE_FULL`): it holds no
voice yet, and the noise of the room stays a thin line. What the list shows is `library.arrange`: the takes, newest first as the
workspace holds them, narrowed by the filter words and by the choice above the list, in the order chosen there. It reads only
what the takes already hold, never their audio.
The totals beside **Takes** work the same way: `take.kept_seconds` is the kept clip's length as its sidecar says (read
when the list loads and set at Keep), and `take.clip_seconds` is the original less its cuts, from the recipe and the
frame count. `manifest.tally` adds up what an export would hold from the sidecars alone, without the SHA-256 check.

`session/advisor.py` runs it. It works out the advice on a worker thread, caches it per take under the recipe it was
made for (a result for an older recipe is dropped), follows the clip as it is edited, and applies a fix through
`Editor.apply_auto_fix`, which adds **all** of its steps to the undo history as one. The Check tab's card (`AutoCard` in
`ui/inspector.py`) only shows what the advisor holds.

## A long take

A 45-minute stereo take is 950 MB of float32, so nothing may copy it whole when it does not have to. Everything that measures
works from `take.mono`, made once. `audio_core.frame_energy` works out the energy of each 20 ms frame a block (`ac.BLOCK`
samples) at a time, and the measurements that need it take it as `energy=` instead of each working it out again; the loudness
filter, the peak pyramid and the clipping count go a block at a time too, and `audio_core.resample` does a long input in
overlapping blocks that give exactly what one call would. `render.finish` clips in place.

`audio_import.fit` decides, from the length and channels alone, whether a recording can be worked on here: refused past 70%
of the computer's memory (`physical_memory`, from Windows), asked about past 35% or an hour. `memory_needed` counts 4 bytes a
channel and 20 more a frame, measured: a one-hour stereo take, imported, measured and split, peaked at 3.75 GB against the
4.46 GB it counts. `store.Importing` copies a recording in a block at a time, writing the original under a temporary name as it
goes. FFmpeg's decode, and closing, syncing and renaming the original (Windows looks a long file over as it is closed, a third
of a second for 45 minutes), happen on threads of their own, and `step()` returns without waiting for them. `Importing.run`
does it all at once, for a short import. It works out the mono mix a block at a time as it copies, into `take.cache['mono']`,
because working it out afterwards held the window for 1.5 s. `Measurements.pyramid` builds the peaks of a take over
`PYRAMID_AT_ONCE` samples in the background (the window asks for them first, before the spectrogram), and the waveform says it
is being drawn until they arrive.

## Threads, the tick and the clock

- **Device threads.** The microphone and loopback callbacks copy audio into buffers and nothing else.
- **The main thread** runs `Session.tick()` about twenty times a second from a `QTimer`. `tick()` reads the meter, writes
  what has been recorded to the spool file, notices a device that has stalled, ends a recording when its stop tail is over,
  moves the playhead, writes the autosave files that are due, and delivers finished jobs.
- **Worker threads** (`jobs.py`) do the slow work: measuring, rendering for playback, FFmpeg, and the speech recognizer. A
  job's result waits in a queue until `tick()` hands it to the main thread, so no code outside `jobs.py` needs a lock.
  Jobs are given a frozen copy of the recipe, so edits made while they run cannot change what they render.
- **Lanes.** Draft transcripts run in a lane of their own, one at a time, because there is one recognizer and a draft takes
  seconds; measuring, the spectrogram, the outlines in the list and Auto analyze share the `work` lane. In each lane the
  jobs for the take in front (`Jobs.front`) go first. A draft is dropped before it starts if its take has been discarded or
  a newer draft asked for (`wanted`), and closing drops everything queued, so it waits for nothing.
- **The clock** is injected, so the recording state machine and the stop tail run in tests without sleeping.
- **A script run** (`session/run.py`) is ticked right after the recording. It watches each take of a script line: once
  `analysis.live_pause` has heard the voice in the loudness the capture keeps of each block, and the room has been quiet for
  the pause chosen, it stops the take as Stop does. When the take ends it moves to the next line, counts in the next take
  against the clock, or records the line again. It never keeps and never touches the permission: that stays with Keep
  selected takes.
- **Record from here** (`session/punch.py`, with its plain functions in `core/punch.py`) is ticked between the two. The microphone
  is open from before the first sound is played, and all of it is recorded. Where the new recording takes over is worked out
  afterwards, from two moments on `time.perf_counter`: when the player's last sample is heard (`Player.ended_at`) and when each
  block was captured (`Capture.seconds_at`), both with the delay the driver reports. A delay that is not reported makes the
  pause at the join longer and never cuts a word. The new take's original is the old one up to the point, then the new
  recording from up to a second before it took over; that second is hidden by an ordinary cut with `punch: true`, which the new
  take starts with, so rendering, Check joins, manifests and older versions need to know nothing about it. A part of a
  split take carries those cuts over (`joins_between`), because a part starts from the original.
- **The room check** (`session/roomcheck.py`) is ticked after the script run. It opens the microphone with a Capture of its
  own, not through the recording, so no spool is written and no take is made, and hands the recording's input back armed if
  it was. It moves on by the audio that arrives (three seconds of room, then the sentence until `live_pause` hears it end)
  and judges both parts with `analysis.room_check`, which measures them as the Check tab measures a take and ranks them by
  the same named limits (`rank_speech`, `rank_noise`, `PEAK_OK_DBFS`, `CLIPPED_MAX`). Only that result is kept: the samples
  and the Capture are let go as soon as it is worked out, and a test holds the Capture by a weak reference to prove it.

## Devices

Windows offers each device through four audio interfaces, and the sound library lists all of them: MME, which cuts names
at 31 letters and reports 44.1 kHz for everything; DirectSound; WASAPI; and WDM-KS. `devices.py` lists WASAPI's entries
only, which is one for each device with its full name and the rate it runs at, and starts on WASAPI's default, which is the
device Windows' Sound settings name. The `all_interfaces` setting lists every interface, with the interface after the name,
and when WASAPI has no device of a kind (no microphone in a remote desktop session) every interface is listed anyway.

The microphone, the input of a several-input device and the output are remembered by the name shown. `devices.match` finds a
remembered name in the list shown now: the same name, else the device's own name without the interface (0.6 kept
`Microphone  [MME]`), else a name cut at 31 letters, but only when it fits one device. Anything else falls back to the
default rather than guess. A microphone is opened with all its inputs and the callback keeps the ones wanted, because WASAPI
may refuse to open part of them.

System audio is opened in floating point, which is how Windows mixes what it plays, so nothing is lost before the original
is saved in 24 bits; a loopback that refuses floating point is opened in 16 bits, as every one was until 0.7.

## Starting up

The desktop icon runs `pythonw.exe -m recorder`, which has no console, so `launch.py` supplies what a console would have
been used for. It writes `voice-slate.log` (and, if a native library crashes, `voice-slate-crash.log`) beside the
settings file, replaces the missing `stdout` and `stderr` with the log, and shows an error window for a failure that
would otherwise be silent. An error that nothing caught, on any thread, is logged and then passed to the window through its
`unexpected` signal, so it is shown rather than lost; the window shows each message once, because a fault in something that
repeats would otherwise open a dialog twenty times a second. A named mutex allows one copy at a time: a second start brings
the first window forward and exits. `shortcut.py` makes the `.lnk` through Windows' own COM interfaces with `ctypes` and gives it the same
application id as the running program, so the taskbar groups the window with the icon it was started from. Neither module
imports Qt, and `python -m recorder --check` reports what is installed without opening a window.

`hotkey.py` is what lets the record key work while another program has the focus, which a Qt shortcut cannot do. It asks Windows
(`RegisterHotKey`, through `ctypes`) to tell the program when that one key is pressed, so it never sees any other key, and
it hears the answer in Qt's event loop through a native event filter. `ui.run()` gives the window a `GlobalKey`; the window
runs the same Record command a click does, and gives the key back when it closes or when Settings turns it off. It is off unless
the settings turn it on. `parse_key` says which keys can be the record key: a function key, or a letter or digit held with Ctrl or
Alt, so that it cannot be typed by accident. While a recording runs and the window is not the active one, `ui/badge.py` shows a small
sign on top of everything, which takes no focus. A window built without a `GlobalKey` (every test and `tools/shoot.py`) keeps the
key as an ordinary shortcut, so nothing but the real program ever takes a key from the machine it runs on.

`ui.run()` sets the look before the window is built: the language (`i18n.use`), the theme (`palette.use`) and the size, which is
Qt's `QT_SCALE_FACTOR`, read as the application starts. That is why Settings says they apply at the next start.

The installed program is not frozen into an `.exe`. `tools/build_installer.py` puts a relocatable CPython (fetched by `uv`) and the
pinned packages in a folder, removes what the window does not use from Qt and Python, and opens the real window from that folder as
a test, before Inno Setup packs it (`installer/voice-slate.iss`). A real Python is what lets `setup-transcripts.bat` make its
environment there too, Qt stays a plain library that can be replaced, and virus scanners flag it less often than a frozen program.
It installs per user, so the program folder is writable.

`tools/build_store.py` makes the Microsoft Store package from the same folder and `installer/AppxManifest.xml`. Nothing in an
installed package can be written, and new parts of the program may not be fetched later. So it brings the speech recognizer, and
`recorder/store_app.py` sends the speech model to the package's data folder, which Windows removes with the program. Windows
also shows a packaged program a private copy of new folders in `%APPDATA%` and `%LOCALAPPDATA%`, while a folder that is already
there is shared. That is why `handoff.py` must only look for Voice Lab's inbox in `%LOCALAPPDATA%\Fels` and never make that folder.

A release is made by `.github/workflows/release.yml` from a version tag, after the tests pass on that commit. It builds the
installer and `SHA256SUMS`, has GitHub attest both (`actions/attest`), puts them on a draft release, and checks the draft's own
files on another runner (`tools/check_release_files.py`) before it publishes. Voice Lab's release checks its files the same
way, so the apps of Fel's Studio can be checked alike.

## Keeping the person's audio safe

- While a take runs, `Capturing.tick` writes what has arrived to a `store.Spool` in `masters/`, and forces it to the disk
  every two seconds. The audio callbacks stay out of this: they only fill buffers. A failure here never touches the
  recording, which is in memory anyway. `Library.load_takes` makes a take of any spool it finds (`_recover_spools`), flagged
  *interrupted*, unless a recording is running, because its spool is in the same folder.
- The original is written (to a temporary file, then renamed) when recording stops. If it cannot be written, the take
  stays in memory flagged *Not saved*, its spool stays on disk, and the window refuses to close until it has been written.
- Exports, sidecars and settings are written atomically (temporary file, then rename), and recordings and sidecars are forced
  to the disk first (`store.sync_file`), because a file renamed while it is still in Windows' cache can be empty after a power
  cut. Names are never overwritten: a clash gets a numeric suffix. A damaged `speakers.json` or `settings.json` is moved aside
  and rebuilt, never overwritten.
- `Library.keep` finishes both the WAV and the sidecar under temporary names before either goes in place, and only then sets
  `export_path`, which is what makes a take count as kept. A Keep that fails leaves the take as it was and still being
  autosaved. SoundFile reports failures as `RuntimeError`, so `_write_audio` turns them into `OSError`, which is what the
  window catches. Tests of this must make the real write fail (a folder standing where the file has to go), not raise a
  stand-in error.
- A sidecar is a text file that can be edited or arrive from elsewhere, so `Library._check_fields` checks the kind of every
  value it uses. One bad value costs that clip, which is reported, and not the whole list.
- An output folder on a drive that is not connected looks empty to everything that reads it, so `store.out_of_reach` is
  asked first: at the start, when Settings changes the folder, on *Try again*, and before Record, Import, New speaker and
  the Folder button. A folder that is there, or that can be made where it should be (as on the first start), is in reach.
  One that is not is never read or made, the window says which folder it is and what to do, and the `root` setting is
  never changed by the program.
- Discard goes through `send2trash`, so it is recoverable. If the Recycle Bin is not available the person is asked
  before anything is deleted for good.
- Each export's SHA-256 goes in its sidecar.
- The work on a take that Keep has not written (its recipe, its text and its label) is saved to `masters/<name>.autosave.json`.
  `session/autosave.py` marks a take when the bus says `edits` changed, or `meta` with that take as its payload, writes it
  once the take has been still for a second (or after five seconds of steady change, such as typing), and writes everything
  waiting when another take is opened and when the session closes. `Library.autosave` writes the file and
  `Library.load_unkept` reads it back, checking it against the original it sits beside (name, sample rate and length) and
  its recipe by the same rules as a sidecar's (`Library._recipe_from`). A file that fails is left alone, and the take loads
  as it was recorded, with the reason in `take.autosave_problem`. The permission tick is never in it, as it is never
  remembered. Keep deletes it, and Discard sends it to the Recycle Bin with the other files. A failed write is reported
  once and tried again; closing with a write still failing refuses once, and then lets go, so a broken folder cannot trap
  the window.
- A kept take is compared with what its sidecar holds (`Take.changed`). While they differ it has an autosave file too, read
  back by `Library.load_kept`, and its card says *Changed*. The file carries the SHA-256 of the kept WAV it builds on, so one
  left behind by a Keep that could not delete it is ignored. `Library.revert` drops the changes. A label goes straight into
  the sidecar, as it changes nothing about the clip, and new words for the origin or allowed use clear the permission tick.

## Moving, copying and listing clips

None of these changes a kept clip, and none goes online.

- **Moving a take** is `Library.move_take`, called through `Workspace.move_take`, which keeps the lists and the open take
  right. The order is what makes it safe. The files are copied to the new speaker's folder under a temporary name and
  compared by SHA-256 (`_copy_checked`); the new sidecar is written, with `speaker`, the new file names and a `moves`
  entry; and only then are the old files removed, the sidecar first (`_remove_old`). A whole copy of the take exists at
  every moment. A failure before the removal removes what was made and leaves the take where it was, and one during it
  comes back as the list of files left behind. A take that is not kept moves its original, writes its autosave at the new
  place, and takes the new speaker's remembered origin and allowed use only if it still had the old speaker's. The tests
  in `tests/test_store_move.py` make every file operation fail in turn.
- **Save a copy** is `share.save_copy`. It reads the kept WAV, resamples it with `audio_core.resample`, and writes it
  through SoundFile to a temporary name and then renames it. It writes 8192 frames at a time: libsndfile's Ogg Vorbis
  writer crashes the whole process (a stack overflow, which no `try` catches) when it is given half a minute of audio in
  one call, and the tests run every encoder on a long clip in a subprocess so that this cannot come back.
- **Send to Voice Lab** and **Save for Voice Lab** use `handoff.py`. The batch checks every selected clip before writing
  any handoff. It reads one clip at a time and checks the hashes again when it packages the kept WAV and sidecar.
  `Batch.handoff` uses a worker for file I/O so the window can show progress and Stop. Each complete file is published
  atomically, using the shared `inbox_write` for sends.
- **Export manifest** is `manifest.collect` and `manifest.write`. A row is built from each sidecar, read by the rules of
  the library (a name that leaves the sidecar's folder is refused), and the WAV is hashed again; a clip that does not
  check out is left out and named. The escaping is described in [Clip format](clip-format.md#manifest-files).
- **The line inside a clip's audio file** is `store.permission_line`, made from the sidecar and written by `_write_audio`
  into the WAV's `LIST` `INFO` chunk when a clip is kept, before its SHA-256 is taken; `share.save_copy` and
  `dataset.Export.add` write it into copies and dataset clips. In a WAV it is set after the audio, so that libsndfile puts the
  chunk after the data, where Windows looks. No clip already kept is rewritten to add it.
- **Export dataset** is `dataset.Export`, fed the rows of `manifest.collect` one at a time by `session/batch.py`. Made from the
  original, a clip goes through `render.export_samples` again at the rate asked for, with the recipe in its sidecar. A split is
  `dataset.split`, before the job starts: the clips are ranked by a hash of their speaker and file name, so the same clips go to
  validation whatever order they come in. The lists of each layout are written by `finish`, from the clips that went in.
- **Backing up and bringing a backup in** are `store.Backup` and `store.BringIn`, both a `store.FolderCopy`: a file is
  copied a block of `COPY_BLOCK` at a time (a generator, so that `session/batch.py` can return MORE between blocks and the
  window keeps moving), fsynced, read back, and must hash as what was read and, for a backup that has one, as its list says;
  only then is it renamed into place. `undo` removes exactly the files and folders it made. `Relocation` predates them and
  copies a whole file at once.
- **Moving an output folder** is `store.Relocation`: every file is copied and compared, and the old files go only when all of them
  have arrived. Stopped or failed on the way, the copies are removed and the old folder stays in use.
- **Drag out** is in `ui/library.py`. A kept card pulled past `startDragDistance` emits `dragRequested`, and the panel
  starts a `QDrag` carrying the file URL of the WAV, offered `CopyAction` only. `run_drag` is the seam the tests use,
  because `QDrag.exec` waits for a real mouse; the drop itself is the system's, and is not tested.

## Long sessions

- **The script** (`session/script.py`) is remembered in `script.json` beside the settings. What has been done of it is never stored:
  `Script.progress` counts `take.meta['script_line']` over the takes of the speaker in front, so it cannot go stale.
- **Many takes at once** (`session/batch.py`) run in `Session.tick`, a slice of 40 ms at a time, on the main thread, because each
  step changes files and lists the window shows. `Batch.keep` takes a statement the window collected. It goes on each take for its
  own Keep with `consent_batch`, and comes off again if that Keep fails: the permission is still never remembered. A step that
  has more of its item to do returns `MORE`, and one waiting on a thread returns `WAIT`; `Batch.part` is how far that item has
  got. `Batch.import_files` and `Batch.split` use this, so a long import or split shows its progress and can be stopped. The
  window imports at once only when every file's length is known and they come to under five minutes in all.
- **The reading check** (`core/reading.py`) compares words with `difflib`, without capitals or punctuation, and letter by letter in
  languages written without spaces. `workspace.reading_of` gives the check for a take, or None when the draft was made before the
  latest cuts, and `Drafts` asks for a new draft when that happens.
- **The words** come from the recognizer in seconds of the edited clip, and `Drafts` stores them in seconds of the master, as the
  edits are. The recognizer's times are rough, so `render.word_to_master` keeps a word in the kept part that holds its middle: an
  edge that falls across a join would put the whole cut inside the word. `analysis.quietest_near` moves the edges of a word to the
  quiet beside it. `ui/words.py` shows them as links in a text view, which gives the keyboard and a screen reader what they need.
- **Splitting** (`analysis.split_ranges`, `Workspace.split_take`) makes ordinary takes with their own originals, cut in the middle of
  pauses, and leaves the long take alone. `Workspace.split_part` makes one part, writes its original and lets go of its audio;
  `split_done` lists and opens them. The window runs the parts through `Batch.split`.
- **Busy**: anything the window waits for on a take over two minutes long (Keep, Play, opening it, looking for pauses) runs inside
  `MainWindow._busy`, which shows the wait cursor and a status line first. A notice about what went wrong is shown after it.

## The window

- **`session/bus.py`** carries topics (`takes`, `current`, `meta` (with the take whose text changed, when that is worth
  saving), `edits`, `selection`, `playhead`, `recording`, `run`, `room`, `analysis` and so on). The window marks the parts that heard a
  topic and redraws them once per event-loop turn (`MainWindow.flush`).
- **`ui/actions.py`** defines every command once (`SPEC`: name, icon, shortcuts, tooltip). Toolbar buttons, menus and
  shortcuts all use the same `QAction`, so a command is enabled, disabled and described in one place.
- **`ui/dialogs.py`** is the only place that opens a modal dialog or a context menu, behind a small `Dialogs` class that
  tests replace with canned answers, so no test can block on a dialog.
- **`ui/timeline.py`** draws the waveform into a cached pixmap and only redraws the cursor, selection and edits when
  they change. The waveform, spectrogram and overview share one `ViewRange`.
- **`ui/theme.py`, `palette.py`, `icons.py`** hold the themes (a palette for each, one stylesheet, pixel-sized fonts so the
  window scales as a whole) and the icons, which are SVG geometry drawn in code. No colour is written anywhere else, and
  `tests/test_ui_access.py` measures the contrast of each theme.
- **`i18n.py`, `ui/translate.py`** translate the window. The English text is the key. The helpers in `ui/widgets.py` translate what
  they are given, and `translate_tree` goes over a finished window or dialog. Translate messages and refusals with `tr()`
  before inserting values with `.format(...)`. Keep file names, device names and raw diagnostic output in fields. The
  on-disk formats use stable English identifiers. The window loads Qt's language catalogue for standard controls. The Open
  and Save dialogs stay Windows' own, in Windows' language, unless a different language is chosen in Settings: then they
  are Qt's, in that language (`translate.native_pickers`). `tools/strings.py` lists the keys each language lacks. The tests check the fields and exercise translated
  messages from room checks, transcript setup, exports and the main window.
- **`ui/toolbar.py`** collapses labels, then icons, then buttons into a "more" menu as the window narrows, so nothing is
  clipped at the minimum size of 1100 by 600.

## Tests

`python -m pytest` runs the suite, with no device, display or network:

- The session, store, core and settings tests use fakes from `tests/helpers.py` and `tests/conftest.py`: a fake capture,
  a fake player, a controllable clock, and a stand-in Recycle Bin.
- The window tests run on Qt's **offscreen** platform with canned dialogs. They load the system's fonts, because the
  offscreen platform finds none on Windows. They deliver mouse events directly rather than through `QTest.mouseMove`,
  which proved unreliable.
- Rendering and Keep are tested against generated audio with known properties.

`tools/synthetic.py` and `tools/shoot.py` build the screenshots in `docs/images` from generated audio, with a temporary
library, so the pictures never contain a real recording.

## Extending it

**A new edit operation.** Add it to `core/edits.OPS` and `validate_edits`, give `History` a method, apply it in
`core/render.py`, add a command to `ui/actions.SPEC` and a button, and describe it in [Clip format](clip-format.md). The
sidecar stays on schema `v2` while old files still load.

**A new processing step.** Add its defaults and limits to `core/chain.py` (`normalize` fills missing keys, so older
sidecars still load), run it in `core/render.py`, add a card to the Process tab, and document it.

**A new automatic repair.** Add a finding and its step to `core/autofix.diagnose`. The step must be tried on a copy of
the recipe, leave a clip that Keep accepts, and be one that a second look at the fixed clip does not want to repeat. Add
its key to `SHOWN_AFTER`, so the card says what changes, and test it on generated audio that has the fault.

**A new keep rule.** Change `audio_core.keep_problems` and the checklist in `session/workspace.readiness`; they must agree,
because the checklist is what the person sees and `keep_problems` is what enforces it. The permission, origin and
allowed-use rules are not to be loosened: see [Responsible use](responsible-use.md).

**A new purpose.** Add it to `audio_core.PURPOSES`. Everything else reads the rules from there.

**A new language.** Add it to `i18n.LANGUAGES` and `WINDOWS_LANGUAGES`, and put a file in `resources/lang`. See
[CONTRIBUTING.md](../CONTRIBUTING.md#making-a-change).

Each of these needs tests alongside it.
