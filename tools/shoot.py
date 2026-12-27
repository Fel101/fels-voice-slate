"""Render every state of the window to PNG with synthetic audio, so the look can be checked and the README illustrated.

    python tools/shoot.py [--out DIR] [--scale 1.5] [--size 1440x960] [--theme light] [--only edit process ...]

It needs no microphone, speaker or recording: the take is generated (tools/synthetic.py) and the library is a temporary
folder that is removed afterwards. Run it with the same Python as the recorder.

The pictures come out the same size on every display (1440 by 960 by default, whatever the display's own scaling is);
--scale makes them larger.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

STATES = ['edit', 'process', 'check', 'analyze', 'record', 'empty', 'compact', 'reading', 'script', 'countin', 'punch', 'light',
          'settings', 'about', 'shortcuts', 'copy', 'handoff', 'manifest', 'dataset', 'speaker', 'keepmany', 'handsfree',
          'roomcheck']
DIALOGS = ('settings', 'about', 'shortcuts', 'copy', 'handoff', 'manifest', 'dataset', 'speaker', 'keepmany', 'handsfree',
           'roomcheck', 'roomspeak')
RUN = ('countin', 'runlisten', 'runheard')
# drawn only when asked for with --only, to look at a state the documents do not show
CHECKS = ['unreachable', 'runlisten', 'runheard', 'roomspeak', 'delivery', 'markers', 'punchrecord', 'punched']
PUNCH = ('punch', 'punchrecord', 'punched')
# What is typed, read and heard in the pictures, in the language of the window. 'heard' is the first line of the script as the
# recognizer heard it, with two places that differ, 'marked' the word of it that is selected, and 'misread' the second line with
# one word that differs.
WORDS = {
    'en': {'voice': 'My voice', 'microphone': 'Microphone', 'headset': 'Headset Microphone', 'speakers': 'Speakers',
           'origin': 'Recorded by me, in my room, microphone only', 'use': 'Personal voice projects',
           'sample': 'The morning ferry left the harbour just as the fog began to lift from the water, and the gulls followed '
                     'it out past the lighthouse.',
           'script': 'The morning ferry left the harbour just as the fog began to lift.\n'
                     'A few gulls followed it out past the lighthouse.\n'
                     'By noon the water was calm and the sky was clear.\n'
                     'Nobody on the quay said a word until it was gone.',
           'heard': 'The morning ferry left the harbour as the fog started to lift.', 'marked': 5,
           'misread': 'A few gulls followed it out past the light.'},
    'de': {'voice': 'Meine Stimme', 'microphone': 'Mikrofon', 'headset': 'Headset-Mikrofon', 'speakers': 'Lautsprecher',
           'origin': 'Von mir aufgenommen, nur mit Mikrofon', 'use': 'Eigene Sprachprojekte',
           'sample': 'Die Morgenfähre verließ den Hafen, gerade als sich der Nebel vom Wasser hob, und die Möwen folgten ihr '
                     'bis hinter den Leuchtturm.',
           'script': 'Die Morgenfähre verließ den Hafen, gerade als sich der Nebel hob.\n'
                     'Ein paar Möwen folgten ihr bis hinter den Leuchtturm.\n'
                     'Gegen Mittag war das Wasser ruhig und der Himmel klar.\n'
                     'Niemand am Kai sagte ein Wort, bis sie verschwunden war.',
           'heard': 'Die Morgenfähre verließ den Hafen, als sich der Nebel lichtete.', 'marked': 4,
           'misread': 'Ein paar Möwen folgten ihr bis hinter den Turm.'},
    'es': {'voice': 'Mi voz', 'microphone': 'Micrófono', 'headset': 'Micrófono de los auriculares', 'speakers': 'Altavoces',
           'origin': 'Grabado por mí en mi cuarto, solo con micrófono', 'use': 'Proyectos de voz personales',
           'sample': 'El ferri de la mañana salió del puerto justo cuando la niebla empezaba a levantarse del agua, y las '
                     'gaviotas lo siguieron más allá del faro.',
           'script': 'El ferri de la mañana salió del puerto justo cuando la niebla empezaba a levantarse.\n'
                     'Unas gaviotas lo siguieron más allá del faro.\n'
                     'A mediodía el agua estaba en calma y el cielo despejado.\n'
                     'Nadie en el muelle dijo una palabra hasta que desapareció.',
           'heard': 'El ferri de la mañana salió del puerto cuando la niebla comenzaba a levantarse.', 'marked': 7,
           'misread': 'Unas gaviotas lo siguieron más allá del puerto.'},
    'fr': {'voice': 'Ma voix', 'microphone': 'Microphone', 'headset': 'Micro du casque', 'speakers': 'Haut-parleurs',
           'origin': 'Enregistré par moi, dans ma chambre, au micro seul', 'use': 'Projets vocaux personnels',
           'sample': "Le ferry du matin a quitté le port juste au moment où la brume se levait sur l'eau, et les mouettes l'ont "
                     'suivi au-delà du phare.',
           'script': 'Le ferry du matin a quitté le port juste au moment où la brume se levait.\n'
                     "Quelques mouettes l'ont suivi au-delà du phare.\n"
                     "À midi, l'eau était calme et le ciel dégagé.\n"
                     "Sur le quai, personne n'a dit un mot avant qu'il ne disparaisse.",
           'heard': 'Le ferry du matin a quitté le port au moment où la brume se dissipait.', 'marked': 7,
           'misread': "Quelques mouettes l'ont suivi au-delà du port."}}


spoken = WORDS['en']                        # main() sets it to those of the window's language


def phrase(what):
    return spoken[what]


def parse():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--out', default=str(ROOT / 'docs' / 'images'), help='folder for the PNG files')
    parser.add_argument('--scale', type=float, default=1.0, help='display scale, for example 1.5 for a sharper picture')
    parser.add_argument('--size', default='1440x960', help='window size, WIDTHxHEIGHT')
    parser.add_argument('--theme', default='dark', choices=('dark', 'light', 'contrast'), help='the look of the window')
    parser.add_argument('--language', default='en', help='the language of the window, such as de')
    parser.add_argument('--only', nargs='*', choices=STATES + CHECKS, help='render only these states')
    return parser.parse_args()


def free_drive():
    """A drive letter with nothing on it, so the picture of a folder that cannot be reached shows no real folder."""
    import string
    return next(Path(f'{letter}:/') for letter in reversed(string.ascii_uppercase[3:]) if not Path(f'{letter}:/').exists())


def build_session(work, root=None):
    from recorder import capture, settings
    from recorder.jobs import Jobs
    from recorder.session import Session
    from recorder.store import Library
    import synthetic

    capture.list_microphones = lambda every=False: [(1, f'{phrase("microphone")} (Studio USB Mic)'),
                                                    (2, f'{phrase("headset")} (Realtek(R) Audio)')]
    capture.default_microphone = lambda: 1
    capture.list_loopbacks = lambda: [(9, f'{phrase("speakers")} [Loopback]')]
    capture.default_loopback = lambda: 9
    capture.input_channels = lambda device: 1
    settings_file = work / 'settings.json'
    root = root or work / 'clips'
    settings.update({'root': str(root)}, settings_file)
    session = Session(settings_file=settings_file, jobs=Jobs(inline=True), player=synthetic.NullPlayer(),
                      library=Library(root, trash=lambda paths: None))
    return session


def hurried(rate):
    """The take as someone in a hurry might record it: quiet, with a long wait before the first word and a long pause."""
    import numpy as np

    import synthetic
    x = synthetic.take(14.0, level=0.4, noise=0.0006)
    room = np.tile(x[:int(0.45 * rate)], 8)                  # the room's own noise and hum, to fill the extra silences
    pause = int(4.5 * rate)
    return np.concatenate([room[:int(2.0 * rate)], x[:pause], room[:int(1.4 * rate)], x[pause:]])


def seed(session, rough=False):
    """A speaker with four takes: one imported and kept, one from system audio, one kept, and the one being reviewed."""
    import numpy as np

    import synthetic
    workspace, rate = session.workspace, synthetic.RATE
    workspace.add_speaker(phrase('voice'))
    x = synthetic.take(14.0)
    older = [('import', np.roll(x, 150000)[:int(13.6 * rate)], True), ('system', np.roll(x, 90000)[:int(9.8 * rate)], False),
             ('mic', np.roll(x, 40000)[:int(11.2 * rate)], True)]
    for source, samples, keep in older:
        workspace.add_take(samples, rate, source, {})
        if keep:
            workspace.set_meta(transcript=phrase('sample'), origin=phrase('origin'), allowed_use=phrase('use'),
                               consent_confirmed=True)
            session.keep()
    workspace.add_take(hurried(rate) if rough else x, rate, 'mic', {})
    return x


def settle(app, session, rounds=8):
    for _ in range(rounds):
        session.tick()
        app.processEvents()


def make_window(app, session):
    from recorder.ui.main_window import MainWindow
    window = MainWindow(session=session)
    window.timer.stop()                      # the pictures are taken by hand; nothing should move underneath them
    return window


def measure(app, window):
    """Run the measurements for the current recipe now, instead of after the usual 200 ms wait."""
    window._analysis_timer.stop()
    window._request_analysis()
    for _ in range(30):
        settle(app, window.session, rounds=2)
        if window._derived() is not None:
            break
    window.inspector.refresh_analysis(window._derived())


def review_take(app, window):
    """The take being reviewed: a draft transcript, statements entered, permission not yet ticked, one cut."""
    session = window.session
    take = session.current
    session.drafts.receive(take, phrase('sample'), None)
    session.workspace.set_meta(origin=phrase('origin'), allowed_use=phrase('use'))
    session.editor.set_selection(7.30, 7.62)
    session.editor.cut_selection()
    session.workspace.confirm_transcript()
    session.editor.set_selection(4.62, 5.43)
    session.editor.set_playhead(6.35)
    window.flush()
    settle(app, session)
    measure(app, window)
    window.editor_panel.view.set(1.0, 11.0)
    from recorder.i18n import tr
    window._show_status(tr('Cut recorded. The master file is unchanged.'))
    return take


def analyze_take(app, window):
    """The hurried take with Auto analyze pressed: the Check tab, opened on what could be better and what Auto fix would do."""
    session = window.session
    session.drafts.receive(session.current, phrase('sample'), None)
    session.workspace.set_meta(origin=phrase('origin'), allowed_use=phrase('use'))
    session.workspace.confirm_transcript()
    window.flush()
    settle(app, session)
    measure(app, window)
    window.actions.auto_analyze.trigger()
    window.flush()
    settle(app, session)
    window.flush()


def read_a_line(session, heard=None):
    """A take of the script line in front, with what the recognizer heard and the times of its words."""
    import numpy as np

    import synthetic
    line = session.script.current
    take = session.workspace.add_take(np.array(session.current.samples), synthetic.RATE, 'mic', {}, script_line=line)
    words = (heard or line).split()
    step = take.seconds / len(words)
    session.drafts.receive(take, heard or line, None,
                           words=[(word, round(i * step + 0.1, 3), round((i + 1) * step - 0.1, 3)) for i, word in enumerate(words)])
    session.workspace.set_meta(origin=phrase('origin'), allowed_use=phrase('use'))
    return take


def reading_take(app, window):
    """A line read from a script with two places that differ, and the words of the take under the waveform."""
    session = window.session
    session.script.load_text(phrase('script'))
    read_a_line(session, phrase('heard'))
    session.editor.select_words(phrase('marked'), phrase('marked'))
    window.flush()
    settle(app, session)
    measure(app, window)
    from recorder.i18n import tr
    window._show_status(tr('Reading check: {count} places differ from the script. The Clip tab shows where. Listen: the '
                           'recognizer can be wrong too.').format(count=2))


def script_take(app, window):
    """The Script tab, part of the way through a script, with a line read twice: once with a word that differs, then as
    written. The list shows the takes in script order, each with its reading check."""
    session = window.session
    session.script.load_text(phrase('script'))
    read_a_line(session)
    session.workspace.set_meta(consent_confirmed=True)
    session.keep()
    read_a_line(session, phrase('misread'))
    read_a_line(session)
    window.flush()
    window.library.show_takes(order='script')
    settle(app, session)
    measure(app, window)
    window.inspector.show_tab(window.inspector.SCRIPT_TAB)


def run_take(app, window, state):
    """A hands-free run through the script: the next line counted in, then recorded, before and after the voice is heard."""
    import synthetic
    from recorder import capture
    session = window.session
    seconds = {'countin': 0.1, 'runlisten': 0.7, 'runheard': 3.6}[state]

    def opened(source, device, pre_roll, channel=None):
        made = synthetic.SyntheticCapture(seconds)
        made.recording = False                  # armed for the count-in, recording once it is over
        return made

    capture.open_capture = opened
    session.script.load_text(phrase('script'))
    session.script.step(1)
    session.run.set_options(next_line=True, stop_after_pause=True, pause_seconds=1.5, auto_start=True, count_in=3)
    session.record_pressed()
    if state != 'countin':
        session.run._deadline = 0.0             # the count-in is over
        session.tick()
        session.run.heard = state == 'runheard'
    window.flush()
    window._tick()
    window._refresh_run()


def punch_take(app, window, state):
    """Record from here: the seconds before the playhead being played, the recording after it has taken over, or the new take."""
    import synthetic
    from recorder import capture
    session = window.session
    seconds = {'punch': 0.5, 'punchrecord': 5.2, 'punched': 7.0}[state]

    def opened(source, device, pre_roll, channel=None):
        made = synthetic.SyntheticCapture(seconds)
        made.recording = False
        return made

    capture.open_capture = opened
    session.punch.start(8.0)
    session.tick()                              # the microphone is sending, so what comes before is played
    player = session.transport.player
    player.position = 1.2
    if state != 'punch':
        player.ended_at = 0.0                   # it has been heard to its end
        session.capturing.capture.elapsed = 2.0
        session.tick()
        session.capturing.capture.elapsed = seconds
    if state == 'punched':
        session.capturing.finish_take()
        settle(app, session)
        measure(app, window)
        return
    window.flush()
    window._tick()
    window.timer.stop()


def room_dialog(session, state):
    """The room and level check: what one check found, with a voice a little low, or the step of reading the sentence. No
    microphone is opened: the result is given, as the check would leave it."""
    from recorder.core.analysis import Room
    from recorder.ui.roomcheck import RoomCheckDialog
    if state == 'speak':
        session.room.phase = 'speak'
    else:
        session.room.result = Room(heard=True, floor_db=-71.8, speech_db=-25.4, floor_at_target_db=-66.4, peak_dbfs=-9.6,
                                   clipped=0.0, hum=None, room='ok', level='warn', headroom='ok')
    dialog = RoomCheckDialog(session)
    if state == 'speak':
        dialog.meter.set_levels(-18.0, -27.0)
    return dialog


def save_picture(widget, path, scale):
    """Save a picture of the widget, `scale` times its size in logical pixels whatever the display's own scaling is."""
    from PySide6.QtCore import Qt
    picture = widget.grab()
    wanted = (round(widget.width() * scale), round(widget.height() * scale))
    if (picture.width(), picture.height()) != wanted:
        picture = picture.scaled(*wanted, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    picture.save(str(path))
    print('wrote', path)


def render(window, app, path, size, scale, before=None):
    """`before` runs once the window has its size, just before the picture is taken: to scroll, say."""
    from PySide6.QtCore import Qt
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    window.resize(*size)
    window.show()
    for _ in range(6):
        app.processEvents()
    settle(app, window.session)                  # the outlines in the list are asked for as the rows are first drawn
    if before is not None:
        before()
        app.processEvents()
    show_extras(window)
    app.processEvents()
    save_picture(window, path, scale)


def show_extras(window):
    """The bottom line with both optional extras set up, whatever this computer has: the takes in the pictures have drafts."""
    from recorder.i18n import tr
    window.status_clean.setText(tr('Cleaning: FFmpeg ready'))
    window.status_drafts.setText(tr('Draft transcripts: ready'))


def scroll_to_end(window):
    """The inspector's page scrolled to its end."""
    bar = window.inspector.pages.currentWidget().verticalScrollBar()
    bar.setValue(bar.maximum())


def main():
    global spoken
    args = parse()
    spoken = WORDS.get(args.language, WORDS['en'])
    size = tuple(int(v) for v in args.size.lower().split('x'))
    os.environ['QT_SCALE_FACTOR'] = str(args.scale)
    from PySide6.QtWidgets import QApplication

    from recorder import i18n
    from recorder.ui import theme
    from recorder.ui.translate import install_qt_language
    i18n.use(args.language)
    theme.prepare_display()
    app = QApplication(sys.argv[:1])
    install_qt_language(app, args.language)
    theme.install(app, args.theme)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    wanted = args.only or STATES
    work = Path(tempfile.mkdtemp(prefix='recorder-shoot-'))
    try:
        for state in wanted:
            if state == 'light' and args.theme != 'light':      # a theme is chosen as the program starts, so this one is its own run
                subprocess.run([sys.executable, __file__, '--out', str(out), '--theme', 'light', '--only', 'light'], check=True)
                continue
            folder = work / state
            folder.mkdir()
            session = build_session(folder, free_drive() / 'voice-clips' if state == 'unreachable' else None)
            if state in DIALOGS:
                from types import SimpleNamespace

                from PySide6.QtCore import Qt

                from recorder import clean
                from recorder.session import run
                from recorder.ui import dialogs
                clean.locate = lambda configured=None: Path(r'C:\Tools\ffmpeg\bin\ffmpeg.exe')   # no real paths in pictures
                fake = {'root': r'C:\Users\you\Recordings\voice-clips', 'asr_language': 'en', 'tail_seconds': 0.5,
                        'outputs': ['Speakers (Realtek(R) Audio)'], 'output_device': 'Speakers (Realtek(R) Audio)'}
                said = {'origin': phrase('origin'), 'allowed_use': phrase('use')}
                totals = {'speaker': (48, 1234.5), 'all': (112, 3001.0)}
                release = {'file': 'signed-release.pdf', 'signed': '2026-09-02', 'expires': '2027-09-02',
                           'notes': 'Covers the narrator of the game, and nothing else.'}
                dialog = {'settings': lambda: dialogs.SettingsDialog(fake),
                          'about': dialogs.AboutDialog, 'shortcuts': dialogs.ShortcutsDialog,
                          'copy': lambda: dialogs.CopyDialog('Welcome back, take two'),
                          'handoff': dialogs.HandoffSaveDialog,
                          'manifest': lambda: dialogs.ManifestDialog(phrase('voice'), totals),
                          'dataset': lambda: dialogs.DatasetDialog(phrase('voice'), totals),
                          'speaker': lambda: dialogs.SpeakerDialog('Sam Rivera', release, True),
                          'keepmany': lambda: dialogs.KeepManyDialog(phrase('voice'), [SimpleNamespace(meta=said)] * 12, said),
                          'roomcheck': lambda: room_dialog(session, 'done'),
                          'roomspeak': lambda: room_dialog(session, 'speak'),
                          'handsfree': lambda: dialogs.HandsFreeDialog({**run.OPTIONS, 'next_line': True, 'stop_after_pause': True,
                                                                        'auto_start': True}, 'F9')}[state]()
                from recorder.ui.translate import translate_tree
                translate_tree(dialog)                  # as dialogs.Dialogs does before it shows one
                dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)        # drawn, but never on the person's screen
                dialog.show()
                for _ in range(4):
                    app.processEvents()
                save_picture(dialog, out / f'{state}.png', args.scale)
                dialog.close()
                continue
            if state in ('empty', 'unreachable'):
                window = make_window(app, session)
                render(window, app, out / f'{state}.png', size, args.scale)
                window.close()
                continue
            if state == 'delivery':                     # an Audition, so the Check tab also measures it against ACX
                session.workspace.set_purpose('audition')
            seed(session, rough=state == 'analyze')
            window = make_window(app, session)
            window.flush()
            settle(app, session)
            if state == 'record':
                import synthetic
                from recorder import capture
                capture.open_capture = lambda source, device, pre_roll, channel=None: synthetic.SyntheticCapture(12.48)
                session.script.load_text(phrase('script'))
                session.script.step(2)
                session.capturing.start()
                window.flush()
                window._tick()
                window.timer.stop()
                window._show_status(i18n.tr('Recording. Press {key} or Stop when finished.').format(key='F9'))
                render(window, app, out / 'record.png', size, args.scale)
            elif state in RUN:
                run_take(app, window, state)
                render(window, app, out / f'{state}.png', size, args.scale)
            elif state in PUNCH:
                punch_take(app, window, state)
                render(window, app, out / f'{state}.png', size, args.scale)
            elif state == 'analyze':
                analyze_take(app, window)
                render(window, app, out / 'analyze.png', size, args.scale)
            elif state in ('reading', 'script'):
                (reading_take if state == 'reading' else script_take)(app, window)
                render(window, app, out / f'{state}.png', size, args.scale)
            else:
                review_take(app, window)
                if state == 'process':
                    session.editor.set_chain('highpass', 'High-pass on', enabled=True, hz=80.0)
                    session.editor.set_chain('limiter', 'Limiter on', enabled=True)
                    session.editor.set_chain('level', 'Gain', gain_db=5.1)
                    window.flush()
                    measure(app, window)
                    window.inspector.show_tab(1)
                elif state in ('check', 'delivery'):
                    window.inspector.show_tab(2)
                elif state == 'markers':                    # three moments marked, the playhead gone to the second
                    for moment in (2.4, 6.35, 9.1):
                        session.editor.toggle_marker(moment)
                    session.editor.set_playhead(6.35)
                    session.editor.went_to_marker(6.35, True)
                    window.flush()
                render(window, app, out / f'{state}.png', (1100, 640) if state == 'compact' else size, args.scale,
                       before=(lambda: scroll_to_end(window)) if state == 'delivery' else None)    # down to the ACX rows
            window.timer.stop()
            window.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    # Let Qt delete the windows and dialogs now, while the interpreter is whole: left for its shutdown, the teardown
    # sometimes aborts, after every picture has been written.
    from PySide6.QtCore import QEvent
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


if __name__ == '__main__':
    main()
