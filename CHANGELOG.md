# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.2.3] - 2026-12-29

**Coming from 1.2.0 on GitHub?** You also get what 1.2.2 brought, which came out only in the
[Microsoft Store](https://apps.microsoft.com/detail/9nm7dgzppvts): the gear menu fits on a laptop screen, the Script tab no longer squeezes
the Keep card, and the bottom line no longer says that something is playing when it has ended. The [changelog](CHANGELOG.md) has
the details.

### Fixed

- **A word beside a cut is no longer struck through by mistake.** In the new draft transcript made after a cut, the word just
  before or after the cut could stand struck through under the waveform, although it was still in the clip. Clicking it then
  brought the cut part back instead of selecting the word.
- **Words, playhead and sound stay together in a clip with many cuts.** The two sides of a cut overlap by the join fade, and that
  was not counted, so times ran 10 ms early for every cut before them. After about five cuts, clicking a word could select the
  sound beside it. The playhead also ran behind the sound, **Play** started a little late, and **Shorten pauses** and **Auto fix**
  cut a little early. Clips you have kept do not change.
- **A quiet room no longer covers the list of takes.** While you recorded, the small waveform in the list was drawn far too tall
  until your first word, as a block over the takes around it. It is now a thin line. The small waveform of a take with a very quiet
  voice was a solid bar. It now has the shape of the voice, and stays small.
- **The words under the waveform follow every new draft.** When a new draft transcript had another word only in the middle, the old
  word stayed on screen. The transcript itself was right.
- **The length after cuts is the clip's own.** The title line, and the total of the takes you selected, showed 10 ms too much for
  every cut.

## [1.2.2] - 2026-12-27

This version came out only in the Microsoft Store. There was no release 1.2.1: that number went to a package that was tried and
replaced before it came out.

### Added

- **A package for the Microsoft Store,** in which Windows installs, updates and removes the program. It brings the speech recognizer
  with it, so draft transcripts only download a speech model. The installer from GitHub works as before.

### Fixed

- **The Script tab no longer squeezes the Keep card.** In windows about 800 to 900 high, and in the smallest, the lines under
  **Ready to keep?** were cut off and ran into each other while that tab was open. Its list now gives way first.
- **The gear menu fits on a laptop.** It was one list of 28 commands, taller than most laptop screens, so the taskbar covered
  **Quit** and most of **Help**. What belongs to a speaker, to takes and to a script is now under **Speaker**, **Takes** and
  **Script**. Every menu in the window now also stays clear of the taskbar.
- **The bottom line no longer says that something is playing when it has ended.** It goes back to *Ready.*, and says *Paused.*
  while a take is paused.

## [1.2.0] - 2026-12-24

**Not tried yet on real devices:** Record from here has been tested with a simulated sound card, not with a real microphone and
headphones. Your first take is never changed by it, so it is safe to try. If there is a long pause at the join, or a word is cut
off, please [open an issue](https://github.com/Fel101/fels-voice-slate/issues/new/choose) and name your microphone and headphones.

### Added

- **Record from here** (`Ctrl+P`), the punch and roll of audiobook narrators. Put the playhead before a mistake: the seconds before
  it are played, and the recording takes over from there. The result is a new take, joined by a cut you can hear, check and
  change. The take before it is not changed. How much is played first is in Settings. See
  [the guide](docs/user-guide.md#record-from-here).
- **A guided check of a computer's own microphone and speakers,** for a copy of the source: `python tools/device_check.py` plays
  made-up sound, listens to it, and says what it measured. Nobody has to speak, and what it records is deleted.
- **Withdraw permission,** for a clip, for several, or for everything a speaker has kept: right-click a take, a selection or the
  speaker list, or use the gear menu. Those clips are no longer sent to Voice Lab, exported, copied or dragged out. The list shows
  them as **No permission**, and can show only them. For a speaker it also covers kept clips the list could not load. The day is
  noted in each clip's details. Voices, datasets and copies already made are not reached.

### Changed

- **The two optional 18+ boxes are beside the permission box,** on the Keep card. They were at the end of the Clip page, where the
  usual window cut the second one off and a German window showed neither. In a small window the card lists two things to do and
  folds the rest away, so that it is no longer squeezed.

### Fixed

- **Taking a permission back on a kept clip lasts.** Unticking the permission box, or one of the two 18+ boxes, changed only the
  window: the box was ticked again after a restart, and the clip still went to Voice Lab, manifests and datasets with the old
  statement. Now the clip's details on disk say so at once. A clip without the permission is not sent or exported until you tick
  the box and update it. Copies already sent or saved are not changed.
- **The two 18+ statements come off when the origin or allowed use changes** also when they were ticked before the permission
  box. They stayed on, and could be kept with another person's origin.
- **A take that is not kept leaves its ticks behind when it moves to another speaker.** It arrived with the permission and the 18+
  statements given for the first person's voice, and could be kept without a new tick.
- **Keeping several takes at once** takes the 18+ statements off a take whose origin or allowed use it fills in, and off a take
  it could not keep, and says how many lost them.
- The README's check of a download works for every version. It named the 1.0.1 installer.

## [1.1.0] - 2026-12-08

### Added

- **Two optional statements on the Clip page,** off unless ticked: the speaker agrees to the voice being used for adult
  (18+) content, and the speaker confirms they are 18 or older. Like the permission box, they are never remembered and
  come off when the permission does, or when the origin or allowed use changes. A clip's details on disk have them only
  when they are ticked, and they go with the clip to Voice Lab. From Voice Lab 1.1.0, an app with 18+ content (such as
  Altera with its separate 18+ add-on) speaks with a voice made from the clip only when both were ticked. See
  [the clip format](docs/clip-format.md#the-sidecar).

### Fixed

- Stopping a long recording needs less memory: the recording is no longer held three times over while it is put together
  (about 1 GB at the peak for a 15-minute stereo take before).
- Two saves of the settings at once (two Voice Slate windows, say) can no longer write into the same unfinished file.
- Voice Slate asks the other Fel's apps for their identity first when it looks for them, as the apps of this suite now
  answer that at once.

## [1.0.1] - 2026-11-27

### Added

- **Voice Lab gets the speaker's name as you wrote it.** A clip sent or saved for Voice Lab now carries the speaker's
  current name in any script, such as 美咲 or Renée, also when you renamed the speaker after keeping the clip. Before,
  Voice Lab showed the name of the speaker's folder, which for a name with no Latin letters was just "speaker". The kept
  clip and its details on disk are not changed.

### Changed

- **A release's end date counts in Voice Lab.** From Voice Lab 1.0.1, a voice made from a clip whose release has
  ended cannot be used for new speech there. To go on, record the renewed release, keep a new clip and send it.
- **The empty screen says how to start:** record about ten seconds, then press Stop and Play, or import audio you may
  use. **Import audio...** is next to **Record**. Play's spoken name follows Play and Pause.
- The issue forms ask how Voice Slate was installed and offer Sending clips to Voice Lab, and questions go to Discussions.
- Links to Altera use its new address, github.com/Fel101/fels-altera.

### Fixed

- Saving the same clip for Voice Lab twice makes the same file. Each save used to stamp the time inside the file.

## [1.0.0] - 2026-11-24

Voice Slate's first finished version, and the first of the four apps of Fel's Studio to reach 1.0.

### Added

- **Send to Voice Lab.** Right-click a kept clip, or several selected with Ctrl or Shift, and choose **Send to Voice
  Lab...**. Each clip waits on Voice Lab's **Cast** page, with its transcript, where it came from and the permission to use
  it, until you import it there as a voice. Voice Lab can be closed while you send. Without Voice Lab on this computer,
  **Save for Voice Lab...** saves `.voiceslate` files to open in Voice Lab later: several clips go into one folder you
  choose, and nothing there is replaced. The kept clip itself is never changed.
- **The suite's clip format, written down.** [Clip format](docs/clip-format.md) describes the `.voiceslate` file, the checks
  a program that receives one makes, and how to write one.
- **Every message in your language.** Notices, progress, warnings and the transcript setup now follow the window's language
  (English, German, Spanish or French), as the menus and buttons already did. Windows' own Open and Save dialogs stay,
  unless you choose a language other than Windows' own: then Voice Slate's dialogs show it.
- **Part of Fel's Studio.** About lists the other three apps, with links, and **Help → Check for updates** shows the version
  you have and opens the releases page in your browser. Voice Slate itself still makes no network connection.
- **Checking the download.** Each release, from this one on, has a `SHA256SUMS` file beside the installer and a GitHub
  attestation that both were built from this repository by its release workflow. The README says how to check them.

### Changed

- Voice Slate uses the Fel's Studio icon family in its window, taskbar, installer and shortcuts.
- Voice Slate and Voice Lab share one file of Fel's Studio code, `fels_suite.py`, with the same tests in both.
- Releases are made by the release workflow alone: it tests the tagged commit, builds and attests the installer, and checks
  the draft release's files before it publishes them.

### Fixed

- Voice Slate writes in its log when it uses the default Fel's Studio folder because the one `FELS_SUITE_DIR` names cannot
  be used.

## [0.7.0] - 2026-11-15

### Added

- **Reading a script hands-free.** Three options, each off until turned on and each remembered, under **Hands-free
  reading...** (`Ctrl+Shift+H`): go to the next line when a take ends; end a take after a pause once the voice has been heard
  (1.5 s by default); and start the next take by itself after a count-in shown on the screen (3 s by default). With the
  count-in on, the record key starts a run through the script, and `Esc` or the record key ends it. `F8` records the line
  just read once more, and keeps the take of it that was there. The program makes no sound, so nothing of the count-in
  reaches a recording. A run only records: it never keeps a clip or ticks the permission box, and the microphone closes when
  it ends unless it was armed before. The sign on top of other windows shows a run between its takes too.
- **Choosing between takes of one line.** The list of takes can be put in script order or oldest first, and narrowed to
  the takes not kept, kept, changed since they were kept, or of the current script line. **Show its takes** on the Script
  tab lists the takes of the line in front, each line there says how many takes it has, and each take of a script line
  shows its reading check in the list. **Discard the other takes of this line...** sends the takes not chosen to the
  Recycle Bin after one question, and leaves the take open and any kept clip.
- **Totals.** Beside **Takes**, the list says how many clips the speaker has kept and how long they are in all, or, while
  several takes are selected, how long those are. The Script tab says what share of the lines have a kept clip and how
  long those clips are, and the manifest and dataset dialogs say how many clips the choice holds and how long they are.
  The totals come from the sidecars and from what the takes hold: no audio is read to add them up.
- **A check of the room and the level before a session.** **Check the room and level...** in the gear menu listens to
  three seconds of quiet and then one spoken sentence, and says in plain words whether the room is quiet enough and whether
  the microphone is set too low or too high, with what to change, by the Check tab's own measures and limits. Nothing it
  hears is written to disk, and the sound is let go once it is measured.
- **Two more dataset layouts, and a split.** **Export dataset...** also writes a Hugging Face audio folder (`metadata.csv`
  beside the clips) and a Kaldi data folder (`wav.scp`, `text`, `utt2spk`, `spk2utt`), each as that tool's documentation
  gives it, and can put 5, 10 or 20 in a hundred of the clips aside for validation, the same clips every time. Every layout
  still gets the `manifest.jsonl` with each clip's origin and allowed use.
- **Two larger speech models for draft transcripts**, for an accent or a language the smaller ones get wrong: `medium`
  (about 1,540 MB, with an English-only model too) and `large-v3-turbo` (about 1,630 MB, every language). The setup
  fetches each from where faster-whisper's own list of models says it is, and does not trust a turbo model that is
  missing the file that says how it hears. A draft of a 9-second line takes about 7 seconds with either on an 8-core
  Ryzen 7, against under a second with `base`, and they use about 2 GB of memory; the README's table now gives every
  model's time and memory, measured on that PC.
- **The permission travels inside the WAV.** A kept clip's WAV now carries one line of plain text in its standard
  information chunk: the clip's id, the name of its sidecar, the allowed use and the date the permission was given, but not
  the origin. Copies and dataset clips carry it too, also of clips kept before, which are not changed themselves.
- **Back up recordings, and bring a backup in.** **Back up recordings...** copies the whole output folder to a place you
  choose, reads every file back and checks it, and writes a list of the files and their SHA-256 beside them. **Bring in a
  backup...** copies one into an output folder that has no recordings yet and checks each file against that list. Both are
  long jobs with progress and **Stop**, and one that stops or fails removes what it copied. The user guide says how to move
  to another PC.
- **An audiobook delivery check.** For an Audition, the Check tab also measures the clip against the limits in ACX's audio
  submission requirements (April 2026): -23 to -18 dB RMS over the whole file, peaks no higher than -3 dB, and a noise floor
  no higher than -60 dB RMS. Each row says what to change in Process when a limit is not met. It is advice, and never stops
  Keep.
- **Markers.** `M` marks a moment to come back to: the newest sound while recording, the moment heard while playing, or the
  playhead; on a marker it takes it away. `Alt+Left` and `Alt+Right` go to the marker before or after, and each is a numbered
  dashed line on the waveform. They are on the original's timeline like the edits, are saved with the take, and go into the
  sidecar as `markers`, which on a kept clip changes alone without changing the clip. A split take's parts keep the markers
  inside them.

### Changed

- **Each microphone and output is listed once, by its full name.** The lists showed every device through each of Windows'
  four audio interfaces, so one microphone came up four times, MME's entry cut at 31 letters, and the user guide said to try
  another entry if one gave no sound. Now each device is there once, as Windows' Sound settings name it, and the microphone
  chosen at first is Windows' default instead of MME's sound mapper. **List every Windows audio interface** in Settings
  brings the full lists back, and they come back by themselves when the usual interface has no device, as in a remote
  desktop session. A microphone, input or output chosen in 0.6 is found again, or the default is used.
- **A take is recorded at the rate the microphone runs at.** The microphone chosen at first was MME's sound mapper, which
  reports 44.1 kHz for every microphone, so an Audition from a 48 kHz microphone was recorded and kept at 44.1 kHz after
  Windows had resampled it. It now comes out at 48 kHz, also from a microphone chosen through MME in 0.6.
- **System audio is recorded at full resolution.** It was asked for in 16 bits, although the original is saved in 24, so
  everything finer than 16 bits' smallest step, about -90 dBFS, was lost. It is now recorded in floating point, as Windows mixes it, and in 16 bits only from
  a device that refuses that. A loopback that will not open no longer leaves its silent feed running.
- A device with more than two inputs is opened with all of them when the first two are mixed, as it already was when one
  input is chosen, because Windows may refuse to open part of them.

### Fixed

- **The right panel's tabs fit the panel in every language.** In German and Spanish the two Auto analyze buttons, and in
  Spanish and French the two copy buttons on the Clip tab, were wider than the panel side by side, and in English a Check
  row with a long value was a few pixels too wide. The whole tab then became wider than the panel, and every row of it was
  cut off on the right. Such buttons now go one above the other when they do not fit, and a Check row's name wraps.
- **The Check tab and the Keep card are in the window's language.** In German, Spanish and French, every measurement on the
  Check tab, what Auto analyze found and would do, the ACX rows' values, the warnings and advice on the Keep card ("Speech is
  at -29.0 dB; the target is -20 dB...") and the count of characters were still in English, because they are built from
  numbers: 35 texts in each language. They are now translated where they are worked out. The note shown while noise
  reduction is on calls it Noise reduction, as the Process tab does, rather than "noise cleaning". A value too long to sit
  beside its name, such as mains hum in French ("60 Hz, 46 dB au-dessus de son voisinage"), goes under it, where it would
  otherwise have made the whole tab wider than the panel again.
- **The rest of the window and its dialogs are in the window's language too.** In German, Spanish and French, the history of
  edits ("Cut 1.00 to 1.50 s"), the bar under the waveform, the Record card, the dates in the take list, nearly every status
  line ("Kept 3 of 3 takes."), the questions before Discard, Split, Move and Delete, the reasons a clip, a copy or a key is
  refused, and parts of the Keep many, Copy, Speaker, Settings and About dialogs were still in English: 223 texts in each
  language. The script's place ("3 of 12") was too. The take list's choices of order and of which takes to show were
  shortened in the middle in all three ("Plus réc…bord"); they now have shorter names that fit. The first entry of the
  history is now called Beginning rather than Start, which is a button's word, and Noise reduction is called that in the
  history as well.
- **A take card's lines fit the card, or end with "…".** The line under a take's name, when and where it comes from, ran off
  the edge of the card with no sign that it was cut: "Aujourd'hui 01:10 · Syst" in French, "Hoy 01:10 · Importació" in
  Spanish, and "Yesterday 23:59 · Sys" in English. Only a take's own label was cut with "…". Now a line too wide first has
  the spaces around its dot taken in and is then cut with "…", and today, yesterday or any month, from any source, fits
  whole in every language: French says "Auj." for today, and Spanish "Importada" and "sep".
- **The Keep card no longer flickers with its lines cut as a take opens.** For about 80 ms after Stop, the Keep card was
  drawn with its new lines squeezed into its old height: the permission statement had 26 of the 48 pixels it needs, so its
  first and last lines were cut, and "Measuring the clip..." and the lines under it were a pixel or four high. Qt shows new
  lines, then lays out the card, then the panel around it, each at a later turn of the event loop, and frames were drawn in
  between. The card is now laid out as soon as its lines change, and as soon as the take opens.
- **Every playback device plays every take.** A WASAPI device chosen in Settings refused any take that was not at the rate
  the device runs at ("Invalid sample rate"), and some WDM-KS devices refused 24 kHz and below. Windows now converts for a
  WASAPI device, a take that a device still refuses is converted to the device's own rate, and the playhead stays with the
  sound. If the device chosen will not play at all, the take plays through Windows' default and the status line says so.
  Tried with silent takes from 8 to 96 kHz on every output of a Windows 11 PC.
- **A recordings folder that cannot be reached no longer looks like an empty one.** With the output folder on a drive that
  was not connected, the window opened with "Ready." and no takes, and Record, Import and New speaker failed with
  "Something went wrong: [WinError 3]". Now the window says which folder cannot be reached and why, that the recordings in it
  are not lost, and what to do, with **Try again** and **Settings...** buttons. Record, Import, New speaker and the Folder
  button explain instead of failing, and no microphone opens. A file standing where the folder should be is told apart the
  same way. The program never changes the output folder by itself or starts a library somewhere else.
- **Draft transcripts no longer hold up everything else.** Drafts shared one queue with measuring and drawing, so after
  importing ten 14-second files, with a recognizer taking 2 s a draft, the Check tab and the spectrogram of the take in front
  came after 18.2 s. Drafts now have a lane of their own and the take in front goes first: the same import showed them after
  0.4 s. A draft for a take discarded meanwhile is not made, the bottom of the window says how many drafts are waiting, and
  closing the window does not wait for them. The audio for a draft is now prepared in the background too.
- **Long recordings no longer freeze the window or need twice the memory.** Importing a 45-minute stereo recording froze the
  window for 2 s and splitting it for 13 s, and the program used 5.6 GB at its peak. Import and Split now go a piece at a time,
  with how far they have got in the status line and **Stop**: the longest pause was 0.1 s, and the peak 3.1 GB. Each part of a
  split is written to disk as it is made. The waveform of a long take is drawn in the background, and opening the take
  after the import no longer holds the window for 2.5 s. Keep, Play, opening a take from the list and looking for the
  pauses of a take over two minutes long show the busy cursor and say what is happening. Play after Normalize went from
  0.36 s to 0.03 s, and each edit of a 10-minute take from 0.3 s to under 0.01 s. A recording too long for this computer's memory is refused before anything is copied, with its
  length, what it would need and how short its parts should be. One over an hour, or that would use more than a third of the
  memory, is asked about first. A stopped import leaves nothing behind.
- **The Keep tooltips say what Keep writes for the take in front.** The Keep command said "Write the 24 kHz WAV" for every
  take, and the Keep button gave the rate but not the bit depth. An Audition is kept at its own rate up to 48 kHz and in 24
  bits; both now say so ("Write the 48 kHz, 24-bit WAV and its sidecar"), as the bottom of the window does.
- `tools/strings.py` writes its list as UTF-8 when it is piped or redirected (`python tools/strings.py | more`). Windows gave
  such an output its old code page, which has no "✓", and the list stopped half way with `UnicodeEncodeError`.

## [0.6.0] - 2026-11-04

### Added

- **Phone recordings can be imported.** With FFmpeg installed, Import reads the M4A that phones and Windows' Sound Recorder
  make, AAC, AMR, WMA and WebM, and the sound of a video (MP4, MOV, 3GP). WAV, FLAC, Ogg, MP3 and AIFF are read as before,
  and a damaged one is still refused, not handed to FFmpeg. Without FFmpeg, the message says how to get it.
- **Several recordings can be chosen at once** in the Import dialog, as dragging several onto the window already allowed.
  One that cannot be read is named, and the rest come in.
- **Export diagnostics...** in the gear menu saves a zip to attach to a bug report: what `--check` says, the settings and the
  end of the log. The recordings folder, the home folder, the user name and the speakers' names and folders are replaced
  in it, however a path is written, and it is saved only where the person chooses.

### Changed

- **Draft transcripts are quicker after the first.** The speech recognizer is kept running between drafts, so the model
  loads once: a draft made again after a cut took 0.4 s instead of about 2 s with the tiny model. A recognizer that stops still
  says why, as before (a Python that cannot start, say), and it stops when the window closes.
- The release workflow no longer replaces an installer already on the Release, such as one built and tried by hand. Its own
  build is then kept with the run.
- The release workflow stops when installing its tools fails, instead of building with what it has.
- The tests run in parallel with `pytest -n auto` (pytest-xdist, for development only).

### Fixed

- Auto-trim, Auto fix and the Check tab find the pauses of a take that is mostly pause, such as one short word in ten
  seconds. The quiet before and after the word counted as speech, so nothing was trimmed. A take with a quiet voice, and one
  with no speech at all, are measured as they were.
- A window that has closed no longer has its last status line read out by a screen reader a moment later.
- `tools/build_installer.py --work` takes a relative folder. Inno Setup looked for the program folder beside its own script,
  so the build stopped at its last step.

## [0.5.0] - 2026-11-02

### Added

- **Purposes.** A take is a *Reference* (6 to 40 s, 24 kHz, as before), a *Sentence* (1 to 15 s, for a dataset or voice
  banking, one sentence at a time) or an *Audition* (3 s to 10 minutes, kept at up to 48 kHz and 24-bit). Each has its own
  length rules, and the checklist, the Check tab, Auto fix and Keep all follow them. Choose what new takes are for under the
  speaker, and change it for one take on the Clip tab. The sidecar and the manifest say which it is.
- **A session mode for long scripts.** The script and your place in it come back when the program starts again. A new
  **Script** tab lists every line and whether it has a kept clip, for the speaker in front, and clicking a line goes to it.
  *Next line to record* (`Ctrl+Shift+Down`) skips what is done, and Keep does too. `Alt+Down` and `Alt+Up` walk the list of
  takes.
- **Several takes at once.** Hold `Ctrl` or `Shift` to select takes, or `Ctrl+A` in the list, then keep, discard or move them
  together, from the right-click menu or the gear menu. Keeping several still needs the statement of permission: a dialog
  shows what the takes say about their origin and allowed use, and Keep stays off until its box is ticked, every time. Each
  clip's sidecar records the statement with how many takes it covered (`consent_batch`). A take that fails a Keep rule is left
  out and named. A long job runs a little at a time, with a Stop button in the status bar.
- **A reading check.** A take read from a script line is compared with what the speech recognizer heard. The Clip tab shows
  the places that differ, *Ready to keep?* mentions them, and one link makes what was heard the transcript. It never stops
  Keep: the recognizer can be wrong too.
- **Editing by clicking words.** A take with a draft transcript shows its words under the waveform. Click a word to select it
  (the edges go to the quiet just outside it), Shift+click to run on to another, and press `Delete` to cut. A word that was cut
  stands struck through, and clicking it brings it back. The words and their times are saved with the take and in the sidecar
  (`words`).
- **Split at pauses...** makes a new take of each part of a long take, cut in the middle of its pauses, with its share of the
  draft transcript. The long take stays. A part's sidecar says where it came from (`split_from`).
- **Consent records for each speaker.** *Speaker details...* keeps the signed release in a `release` folder in the speaker's
  folder, with when it was signed and when it runs out. Once it has run out, no clip of that speaker can be kept until it is
  renewed, and a manifest or dataset leaves their clips out and says why. A release about to run out is mentioned. Each clip's
  sidecar names the release it rests on.
- **Delete speaker...** moves a speaker, their clips and their release to the Recycle Bin, after saying how much that is.
- **Export dataset...** gathers kept clips in one new folder: each clip with its sidecar, or the LJSpeech layout (`wavs` and
  `metadata.csv`), at 16 to 48 kHz, with a `manifest.jsonl` that carries the origin and allowed use. Clips can be made again
  from their original recordings, which keeps detail a 24 kHz clip has lost.
- **A Windows installer that needs no Python.** It brings its own private Python, installs for one person with no
  administrator rights, and adds a Start menu icon. `tools/build_installer.py` builds it, and a new workflow attaches it to a
  GitHub Release.
- **Choosing the hardware.** On a device with several inputs, a picker beside the device chooses which one to record, as a
  mono take; the status line says so when only one of two mixed inputs has sound, which lowers a voice by 6 dB. Settings chooses
  the playback device. The input device chosen is remembered, by name.
- **The record key can be changed** in Settings, to a function key or a letter or number held with Ctrl or Alt.
- **Set from this clip** on the Noise reduction card measures the clip's own noise and sets the noise floor about 5 dB above
  it, which is what Auto fix does.
- **A light theme and a high-contrast theme**, or whatever Windows is set to, and a **size** setting from 100% to 200% for the
  whole window. Without it the program follows Windows' own *Text size* setting.
- **German, Spanish and French.** The window follows the language of Windows, or the one chosen in Settings. Buttons, labels,
  tooltips and dialogs are translated, and so are most messages. Messages built from numbers, and the explanations on the Check
  tab, are still in English, and so are the documents. These translations are new and were not checked by native speakers.

### Changed

- **Recordings now go in your own folder**, `C:\Users\<you>\Recordings\voice-clips`, so that updating or removing the
  program cannot touch them. A copy that already has recordings in its `voice-clips` folder goes on using it, and Settings can
  move them: choose a new output folder, and each file is copied and checked before the old ones go.
- **A recording no longer stops at 40 s.** It runs on to 2 minutes for a Reference, and the take can then be trimmed or split.
  What can be kept has not changed.
- **`F9` in other programs is off until you turn it on** in Settings, because while it is on no other program gets the key,
  and a stray press opens the microphone. If you had it on, turn it on again.
- **While a recording runs with the window out of sight, a small sign stays on top of everything**, with the time and the key
  that stops it. A click on it stops the take.
- **The permission box is now in *Ready to keep?*, beside the Keep button**, so it is always in view, at any window size.
- **The window can be smaller:** 1100 by 600, which fits a 1080p screen at 150%. In a short window the notes fold away with the
  passed checks.
- **The list of takes is a real list.** It can be reached with `Tab` and walked with the arrow keys, a screen reader can read
  its rows, and it draws only the rows on screen.
- **Big libraries open quickly.** A take reads its audio when it is opened, and the takes not used lately let go of it. With
  1,000 kept clips of 13 s, the window opens in about 2.5 s, where it froze for 16, and the program stays between 200 and 450 MB,
  where 500 takes held 1.3 GB.
- **Every control has a name for a screen reader**, focus shows on every control, and the waveform can be reached with `Tab`.
  What the status line says is read out as it changes, so *Kept* or *Take saved* is heard, and the marks in the checklist and
  the script are read as words.
- Draft transcripts run with word times, and a line read from a script is drafted again after a cut, for the reading check.
- The manifest has three more columns at the end: `purpose`, `release_signed` and `release_expires`.
- The dimmest text of the dark theme is a little lighter: it fell just short of the 4.5 to 1 contrast the theme aims for.
- CI now tests Python 3.15 as well.
- The version is 0.5.0.

## [0.4.0] - 2026-11-01

### Added

- **Labels.** Give a take a name in the new field at the top of the Clip tab, with `F2`, or from the take's right-click
  menu. The label shows in the list in place of the take's number, and is saved in the sidecar as an optional `label`
  field (a take with no label has no such field). Changing the label of a kept clip is saved at once, without Keep.
- **Rename speaker...** in the gear menu, and on the right-click menu of the speaker list, changes the name a speaker is
  shown under. Their folder keeps its name, so no clip moves and nothing already kept is touched.
- **A filter box above the list of takes** shows only the takes whose label, transcript or notes contain all the words
  typed, whatever the capitals. The take numbers do not change while it is on.
- **Move to speaker.** A take recorded under the wrong speaker can be filed under the right one: right-click it and
  choose *Move to speaker*, or use *Move take to speaker...* in the gear menu. The files are copied to the new speaker's
  folder and checked, the new description is written, and only then are the old files removed, so a failure leaves the take
  where it was. A kept clip asks first, keeps its permission, origin and allowed use as they were written, and gets an
  optional `moves` list in its sidecar (where it came from, and when); its `speaker` field is the new folder, as programs
  that read the format expect. A take that is not kept moves with its edits and text.
- **Drag a kept clip out of the window.** Pull a kept take's card onto Explorer, a chat window or an audio program to
  copy the clip's WAV there. Only copying is offered, so a drop cannot move a clip out of the library.
- **Save a copy...** (`Ctrl+Shift+S`, the gear menu, or the take's right-click menu) writes a copy of a kept clip as WAV,
  FLAC, MP3 or Ogg Vorbis at 16, 22.05, 24, 44.1 or 48 kHz, made from the kept clip without FFmpeg. The kept clip is not
  touched, and a copy cannot be saved inside the output folder.
- **Export manifest...** in the gear menu lists the kept clips of the open speaker, or of everyone, in a JSON Lines or CSV
  file: `audio_filepath`, `text` and `duration` (the names speech toolkits such as NeMo read), then the speaker, origin,
  allowed use and the SHA-256 of the WAV. Paths are relative to the folder the manifest is saved in. A clip whose WAV has
  changed since it was kept, or whose sidecar does not record the permission, is left out and named, and in a CSV a text
  that a spreadsheet would run as a formula gets an apostrophe in front. See [Clip format](docs/clip-format.md#manifest-files).
- **A take is written to disk while it is recorded.** A `.spool` file in `masters` grows as you record and goes when the
  original is written. If the program or the computer stops in the middle, the next start makes a take of what reached the
  disk, marked *interrupted*: a crash costs the last moment, and a power cut at most two seconds.
- **The input stays armed from one take to the next.** It used to close after every take, so only the first take of a
  session kept its first word, and the meter went dead between takes. A device that failed is not reopened by itself.
- **Audio the device lost is noticed.** The status line says so, the take gets a `dropouts` flag, and *Ready to keep?*
  reminds you to listen for gaps.
- **Go back to the kept clip...** on a take's right-click menu drops the changes made since it was kept.
- The sidecar records when the permission box was ticked (`consent_confirmed_at`) and how much of the recording behind the
  clip is clipped (`measurements.recording_clipped_fraction`). Clips kept before have neither, and no date is made up.
- The README says how to update without losing your recordings.

### Changed

- **The default noise floor is -45 dB, not -25.** On test speech -25 left the clip further from the clean voice than no
  cleaning at all in five of six test conditions, while -45 left it closer in all six. Clips that were already kept hold
  their own setting and do not change. The Process tab now suggests setting it about 5 dB above the clip's noise floor.
- **Auto fix sets noise reduction from the clip's own noise**, about 5 dB above its noise floor, and drops it if it would take
  more than 4 dB from the voice in any band. On a quiet, noisy test take the speech used to gain 12 dB over the noise while the
  consonants lost 9 dB; they now lose under 2 dB, and Auto fix beat no cleaning in all six test conditions.
- **Changing the origin or the allowed use clears the permission tick**, on a take or on a kept clip. The tick is a statement
  about what is written above it.
- A fade, a gain or a Process setting no longer asks you to confirm the transcript again after a cut, and neither does undoing
  back to the cuts you confirmed.
- Script files saved as UTF-8 with a byte-order mark, as Unicode or in the Windows code page now load. A byte-order mark used
  to end up in the first transcript.
- `setup.bat` finds a newer Python through the launcher when 3.12 to 3.14 are not there, and the tests run on 3.14 too.
- The README and the user guide said that edits were "kept beside" the original. That was true only after Keep; it is now
  true of every take, by the autosave file described below.
- The message that appears when the window will not close because something could not be saved now says "everything",
  not "every recording", since it can be the edits of a take as well as its audio.
- The version is 0.4.0 (the previous release was 0.3.0).

### Fixed

- **A draft transcript failed as soon as it held a letter outside plain English.** The recognizer passed its text back in
  the Windows code page and the program read it as UTF-8, so *café* ended in an error about `NoneType`, and Polish, Russian
  or Japanese stopped the recognizer itself. In practice that was nearly every draft in every language but English,
  although the setup offers them. The text now travels in plain ASCII with the other letters as escapes, and an error
  message in the code page is no longer lost on the way.
- **The transcript setup could not work on Python 3.15.** Everything else in the program installs there, but two of the
  recognizer's packages, ctranslate2 4.8.0 and onnxruntime, have no build for it yet, and the most a person saw was pip's
  *No matching distribution found*. The setup now looks for a Python 3.12 to 3.14 beside the one it runs on and makes the
  recognizer's environment with that. If there is none, it says what to install before it asks anything or downloads
  anything. An environment that a failed attempt left behind is made again, or trying again would have failed the same way.
- **On a computer without Microsoft's Visual C++ runtime, only the transcript setup failed**, because the window brings its
  own copy and ctranslate2 and onnxruntime do not. The setup now says so before it downloads anything, and where to get it.
- **A Keep that could not write looked like a success.** No message appeared, the card said *Kept*, no WAV existed, autosave
  stopped, and later edits were lost at the next start. SoundFile reports a failed write with an error of its own, which
  nothing was catching, and the take was marked kept before anything was written. Both files are now finished before either
  goes in place, a message says what went wrong, and the take stays as it was. A test that faked the wrong kind of error is
  why this was not found sooner: the tests now make the real write fail.
- **Gain and the limiter hid clipping.** A clip made from a badly clipped recording measured 0.000%, Auto fix said *Nothing to
  fix*, and the sidecar had no `clipped` flag. Clipping is now counted on the recording as well, on its loudest channel.
- **Noise reduction moved the clip 25 ms late and lost its last 25 ms**, because FFmpeg's filter delays the audio. The delay is
  now measured and taken out.
- **Changes to a kept clip were lost at close, with no warning.** They are now saved like any other work and come back at the
  next start. The take shows *Changed* until *Update kept clip* writes them, and the kept clip stays as it was until then.
- **One damaged sidecar could stop the program opening.** A bad `created` value was enough, and a bad `transcript` failed when
  the clip was opened. Each value is now checked: the clip is skipped and named, and the others load.
- **Errors nothing expected were silent.** They went only to the log, so a button simply did nothing. The window now shows them,
  once for each message. Playing with no output device says *Could not play*.
- Pressing `Space` said *Playing the original* while it played the edited clip.
- *Update kept clip* skipped a line of the script, and so did keeping an older take. The script now moves on only for the line
  on screen.
- A draft that was corrected was recorded as `typed` instead of `edited`, and a clip stopped being `edited` when kept again.
- Flags stayed in the sidecar after the edit behind them was removed. They are now worked out afresh at each Keep.
- Recordings, clips and sidecars are now forced to the disk before they are renamed into place, as the user guide promised for
  a power cut.
- An audio file with no audio in it, or with samples that are not numbers, is refused at import. The second used to write
  invalid JSON into the sidecar.
- A speaker called *Nul*, *Con* or another name Windows keeps for a device could not be saved. They get a folder that works.
- **The edits and typed text of a take that was not kept were lost on a crash or a close.** The original recording was
  safe, but the cuts, the Process settings and the transcript, origin, allowed use and notes lived only in memory until
  Keep, so the take came back as it was recorded. They are now written to an `.autosave.json` file beside the original a
  moment after each change, when another take is opened and when the program closes, and come back when it starts again
  (the status line says so). The permission box is never saved, and neither is the undo history. Keep deletes the file,
  and Discard sends it to the Recycle Bin with the rest. If it cannot be written, the status line says so, and closing
  the window warns once. The file is not part of the clip format, and no program that reads the clips as described there
  sees it.

### Security

- Noise reduction no longer runs an `ffmpeg.exe` found in the current folder. On Windows the standard search of `PATH`
  looks in the current folder first, so a file of that name in whatever folder the program was started from would have run
  in place of the real one. (The icon and `run.bat` start the program in its own folder, so this took a file planted
  there, or a start from another folder by hand.) FFmpeg is now looked for only in folders that `PATH` names in full,
  after the path in Settings, and then in WinGet's folders, as before.

## [0.3.0] - 2026-10-29

### Added

- **Draft transcripts can be set up in one step.** A new copy of the program has no speech recognizer, so *Suggest from
  audio* could only say to read the README. `setup-transcripts.bat` (also offered at the end of `setup.bat`, and by
  *Suggest from audio* when nothing is set up) now asks which model you want (`tiny`, `base` or `small`, 80 to 490 MB)
  and which language you speak, says what it will download, and waits for your yes. It installs faster-whisper from
  PyPI into a folder of its own, `.venv-asr` (about 90 MB, pinned in `requirements-asr.txt`), downloads the model from
  Hugging Face into `models`, runs the recognizer once on a second of silence, and only then fills in the speech
  recognizer lines in Settings. Nothing is written if a step fails, and it can be run again. The program itself still
  never goes online: this is the one script that downloads, and only when you run it and agree.
- `python -m recorder --check` also says whether draft transcripts are ready.

### Changed

- The messages about a missing speech recognizer (the status line, the Settings dialog and its tooltips) now name
  `setup-transcripts.bat` instead of only the README. The README, the user guide, the security policy and the
  third-party notices say what the setup downloads and where from.
- The version is 0.3.0 (the previous release was 0.2.0).

### Fixed

- **The speaker list and the + button stayed switched off after the first recording on a new copy.** On a first start
  there is no speaker, and the first Record creates "My voice" as it begins. The window switched the two controls off for
  the length of that recording, and switched them on again only when the list of speakers changed, which it does not
  when a recording stops. So the list showed only "My voice" and neither it nor + would respond. They now follow the
  recording: off while one runs, on again as soon as it ends. Clicking the list during a recording, which is refused so a
  take keeps its speaker, caused the same lock and is fixed too.

## [0.2.0] - 2026-10-21

### Added

- **`F9` works while another program is in front.** Windows tells the program when `F9` is pressed, so a take can be
  started and stopped from whatever you are reading or playing, and the taskbar button flashes to show it was heard. The
  program is told about that one key and sees no other. **Record key** in Settings turns it off, a key that another
  program already holds is reported and not taken, and a dialog that is open is not interrupted by a recording starting.
- **An icon in the program folder.** `setup.bat` now makes `Fel's Voice Slate.lnk` beside the code, so there is
  something to double-click right where the program was unpacked, and still offers the desktop icon too.
  `python -m recorder --shortcut folder` makes it later. A shortcut file holds the paths of the computer it was made
  on, so it is not part of the repository (Git ignores `*.lnk`): every copy of the program makes its own.

### Changed

- The message for a missing speech recognizer now says to choose one in Settings. Hovering over *Draft transcripts* at
  the bottom of the window shows which settings file is in use, and the log names it on its first line and says at
  start-up whether draft transcripts and `F9` are ready.
- The version is 0.2.0 (the first release was 0.1.0).

## [0.1.0] - 2026-10-20

The first public release.

### Added

- **Recording** from a microphone or from what the computer plays (WASAPI loopback), with a live level meter, an Arm
  option that keeps the last half second before Record, a configurable stop tail, an automatic stop at 40 seconds, and a
  take-length guide.
- **Script mode**: one prompt per take, from a text file.
- **Import** of audio files (WAV, FLAC, Ogg, MP3, AIFF), by button, shortcut or drag and drop.
- **A new window** built with PySide6: speakers and takes on the left, the editor in the middle, and the Clip, Process
  and Check tabs on the right, in a dark theme that scales with the display and keeps everything visible down to 1100 by
  700.
- **Editing** on a waveform with a spectrogram and an overview strip: cut, trim, silence, fade in and out, gain on a
  part, auto-trim of the ends, shortening of long pauses, an Original/Edited comparison, a check of every join, and
  undo and redo with a clickable history.
- **Processing** of the whole take: high-pass filter, hum notch (50 or 60 Hz), noise reduction with the user's own
  FFmpeg, gain with a Normalize button, a peak limiter and an adjustable join fade.
- **The Check tab**: length, speech level, peak, clipping, loudness (LUFS), noise floor, bandwidth, mains hum, and silence,
  measured on the clip exactly as it will be kept.
- **Keep rules** that need a transcript, the origin, the allowed use and a confirmation of permission for every clip.
- **Auto analyze and Auto fix**: one button says in plain words what could be better about a take (long silences, rumble,
  mains hum, noise, a quiet voice, a hot peak), and what Auto fix would change, with the numbers before and after. The
  other button makes the repairs that are safe, in one step that Undo takes back. Noise reduction is used only on a clearly
  noisy clip, and only if it lowers the noise. A clip is never shortened below the 6 seconds that Keep needs.
- **Draft transcripts** with the user's own faster-whisper (optional; nothing is downloaded by the program). Stretches of
  silence are skipped, so a pause is not turned into invented words. The language can be set in Settings, a draft appears
  by itself for a new take, the Clip tab says when one is being made, and a draft that has not been edited follows the
  cuts made to the clip.
- **A desktop icon** (`setup.bat` offers it, or `python -m recorder --shortcut`) that starts the program with no console
  window and closes with it. Only one copy runs at a time: a second start brings the first window forward. Errors go to
  `voice-slate.log`, and a failure at start-up shows a message instead of vanishing. `python -m recorder --check`
  reports what is installed and what is missing.
- **Sidecar format v2**, which records the edit list and the processing settings, the transcript's status and the
  SHA-256 of the exported file. Version 1 sidecars still load.
- **Documentation**: a user guide, responsible-use guidance, the clip format, an architecture overview, and contributing
  and security policies.
- **Recordings beside the program**: the default output folder is `voice-clips` inside the program folder, which Git
  ignores, and which holds a `.gitignore` that ignores everything in it. A folder that OneDrive, Dropbox or the like
  syncs, or that cannot be written to, is not used: the recordings go in the user's own `Recordings` folder instead.
- A test suite of more than 700 tests that needs no audio hardware or display, and `tools/shoot.py` for redrawing the
  screenshots from generated audio.

### Safety and privacy

- The original recording is written to disk the moment recording stops, and is never changed by editing.
- Discard moves a take's files to the Recycle Bin instead of deleting them.
- An imported file's sidecar records the file's name but not the folder it came from.
- A sidecar that names a file outside its own folder, and a `speakers.json` that is not a plain speaker list, are refused.
- The program makes no network connections.
- The limiter's ceiling also holds for the saved 24 kHz file: resampling can push a peak over it, so the limiter runs
  once more after resampling.

[Unreleased]: ../../compare/v1.2.3...HEAD
[1.2.3]: ../../compare/v1.2.0...v1.2.3
[1.2.2]: ../../compare/v1.2.0...8ac24d1
[1.2.0]: ../../compare/v1.1.0...v1.2.0
[1.1.0]: ../../compare/v1.0.1...v1.1.0
[1.0.1]: ../../compare/v1.0.0...v1.0.1
[1.0.0]: ../../compare/v0.7.0...v1.0.0
[0.7.0]: ../../compare/v0.6.0...v0.7.0
[0.6.0]: ../../compare/v0.5.0...v0.6.0
[0.5.0]: ../../compare/v0.4.0...v0.5.0
[0.4.0]: ../../compare/v0.3.0...v0.4.0
[0.3.0]: ../../compare/v0.2.0...v0.3.0
[0.2.0]: ../../compare/v0.1.0...v0.2.0
[0.1.0]: ../../releases/tag/v0.1.0
