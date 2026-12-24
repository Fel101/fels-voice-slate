"""Every command the window offers, once: its name, icon, shortcut and tooltip.

The toolbar buttons, the menus and the keyboard shortcuts all use these QActions, so a command is enabled, disabled
and described in one place.
"""
from PySide6.QtGui import QAction, QKeySequence

from .. import hotkey
from ..i18n import tr
from . import icons

# name: (text, icon, shortcuts, tooltip, checkable)
SPEC = {
    # recording and listening
    'record': ('Record', 'record', ['F9'], 'Start recording, or stop and keep what was captured', False),
    'punch': ('Record from here', 'punch', ['Ctrl+P'], 'Punch and roll: hear the seconds before the playhead, then record from '
                                                        'there. It becomes a new take, and this one stays as it is', False),
    'arm': ('Arm', 'arm', ['Ctrl+M'], 'Open the input so the meter is live, and keep the last half second before Record',
            True),
    'play': ('Play', 'play', ['Space'], 'Play or pause from the playhead', False),
    'stop': ('Stop', 'stop', [], 'Stop playing', False),
    'loop': ('Loop', 'loop', ['L'], 'Loop the selection, or the whole clip when nothing is selected', True),
    'ab': ('A/B', None, ['A'], 'Switch between the original and the edited clip, at the same moment', False),
    'escape': ('Stop or deselect', None, ['Esc'], 'Stop playing; with nothing playing, clear the selection', False),
    # editing
    'undo': ('Undo', 'undo', ['Ctrl+Z'], 'Undo the last change', False),
    'redo': ('Redo', 'redo', ['Ctrl+Y', 'Ctrl+Shift+Z'], 'Redo', False),
    'cut': ('Cut', 'cut', ['Delete'], 'Cut the selection out of the clip. The original recording is not changed', False),
    'trim': ('Trim to selection', 'trim', ['Ctrl+T'], 'Keep only the selection', False),
    'silence': ('Silence', 'silence', ['Ctrl+L'], 'Replace the selection with silence, keeping its length', False),
    'fade_in': ('Fade in', 'fade_in', [], 'Fade the selection in from silence', False),
    'fade_out': ('Fade out', 'fade_out', [], 'Fade the selection out to silence', False),
    'gain': ('Gain...', 'gain', [], 'Raise or lower the selection by a number of dB', False),
    'auto_analyze': ('Auto analyze', 'analyze', ['Ctrl+Shift+A'],
                     'Measure the clip and say in plain words what could be better. Nothing is changed', False),
    'auto_fix': ('Auto fix', 'wand', ['Ctrl+Shift+F'],
                 'Repair what Auto analyze finds, as one step that Undo takes back', False),
    'auto_trim': ('Auto-trim ends', 'auto_trim', [], 'Cut the pauses at both ends of the clip down to 0.15 s', False),
    'shorten': ('Shorten pauses', 'shorten', [], 'Cut long pauses inside the clip down to 0.5 s each', False),
    'check_joins': ('Check joins', 'check_joins', [], 'Play one second either side of each cut, so every join can be '
                                                       'judged', False),
    'split_take': ('Split at pauses...', 'split', [], 'Make a new take of each part of this long take, cut in the middle of '
                                                       'its pauses. The take itself stays', False),
    'cut_start': ('Cut from start to here', None, [], 'Cut everything before the playhead (or the end of the selection)',
                  False),
    'cut_end': ('Cut from here to end', None, [], 'Cut everything after the playhead (or the start of the selection)',
                False),
    'select_all': ('Select all', None, ['Ctrl+A'], 'Select the whole clip', False),
    'set_in': ('Set in point', None, ['['], 'Put the start of the selection at the playhead', False),
    'set_out': ('Set out point', None, [']'], 'Put the end of the selection at the playhead', False),
    'marker': ('Marker', None, ['M'], 'Mark the moment being heard or recorded, to find it again. On a marker, take it '
                                      'away', False),
    'prev_marker': ('Previous marker', None, ['Alt+Left'], 'Move the playhead to the marker before it', False),
    'next_marker': ('Next marker', None, ['Alt+Right'], 'Move the playhead to the marker after it', False),
    # view
    'zoom_in': ('Zoom in', 'zoom_in', ['+', '=', 'Ctrl++'], 'Zoom in (the mouse wheel zooms too)', False),
    'zoom_out': ('Zoom out', 'zoom_out', ['-', 'Ctrl+-'], 'Zoom out', False),
    'fit': ('Fit', 'fit', ['0', 'Ctrl+0'], 'Show the whole clip', False),
    'zoom_selection': ('Zoom to selection', None, ['Z'], 'Fill the view with the selection', False),
    # takes and files
    'keep': ('Keep clip', None, ['Ctrl+S'], 'Write the WAV and its sidecar', False),     # the window names the format
    'discard': ('Discard take...', 'trash', [], 'Move this take to the Recycle Bin', False),
    'rerecord': ('Re-record', None, [], 'Move this take to the Recycle Bin and record again', False),
    'rename': ('Rename take', None, ['F2'], 'Give this take a label to find it by', False),
    'next_take': ('Next take', None, ['Alt+Down'], 'Open the next take down the list', False),
    'prev_take': ('Previous take', None, ['Alt+Up'], 'Open the next take up the list', False),
    'keep_selected': ('Keep selected takes...', None, [], 'Keep the takes selected in the list, with one statement of '
                                                           'permission for all of them', False),
    'discard_selected': ('Discard selected takes...', None, [], 'Move the takes selected in the list to the Recycle Bin',
                         False),
    'discard_others': ('Discard the other takes of this line...', None, [], 'Move the takes of this script line that are '
                                                                             'not kept, apart from this one, to the Recycle '
                                                                             'Bin', False),
    'move_selected': ('Move selected takes to speaker...', None, [], 'File the takes selected in the list under a different '
                                                                      'speaker', False),
    'import_recording': ('Import recording...', 'import', ['Ctrl+O'], 'Copy one or more recordings in as new takes',
                         False),
    'new_speaker': ('New speaker...', 'plus', ['Ctrl+N'], 'Add a speaker', False),
    'rename_speaker': ('Rename speaker...', None, [], 'Change the name this speaker is shown under. Their folder and clips '
                                                       'are not touched', False),
    'speaker_details': ('Speaker details...', None, [], "This speaker's signed release: the file, when it was signed and "
                                                        'when it runs out', False),
    'withdraw_speaker': ("Withdraw this speaker's permission...", None, [],
                         'Stop every kept clip of this speaker from being sent, exported or copied', False),
    'delete_speaker': ('Delete speaker...', None, [], 'Move this speaker, their clips and their release to the Recycle Bin',
                       False),
    'move_take': ('Move take to speaker...', None, [], 'File this take under a different speaker', False),
    'save_copy': ('Save a copy...', None, ['Ctrl+Shift+S'],
                  'Save a copy of this kept clip as WAV, FLAC, MP3 or Ogg, at the sample rate you choose', False),
    'lab_handoff': ('Send to Voice Lab...', None, [], 'Prepare the kept clips for Voice Lab with their transcripts and '
                                                      'permission details', False),
    'export_manifest': ('Export manifest...', None, [],
                        'List the kept clips with their transcripts in a CSV or JSON Lines file, for other programs', False),
    'export_dataset': ('Export dataset...', None, [], 'Gather the kept clips in one new folder, in the layout a speech tool '
                                                      'reads, at the sample rate you choose', False),
    'refresh_devices': ('Refresh devices', None, [], 'Look for microphones and outputs again', False),
    'room_check': ('Check the room and level...', None, [], 'Listen to the room and to your voice for a few seconds, and say '
                                                            'whether the room is quiet enough and the microphone level '
                                                            'right. Nothing it hears is kept', False),
    'open_folder': ('Open output folder', 'folder', ['Ctrl+Shift+O'], 'Show the output folder in Explorer', False),
    'back_up': ('Back up recordings...', None, [], 'Copy the whole output folder to a place you choose, and check every '
                                                   'file', False),
    'bring_in': ('Bring in a backup...', None, [], 'Copy a backup into the output folder while it has no recordings, and '
                                                   'check every file', False),
    'load_script': ('Load script...', None, ['Ctrl+Shift+L'], 'Read prompts from a text file, one line per take', False),
    'clear_script': ('Clear script', None, [], 'Stop using the script', False),
    'prev_line': ('Previous script line', 'chevron_left', ['Ctrl+Up'], 'Go back one line of the script', False),
    'next_line': ('Next script line', 'chevron_right', ['Ctrl+Down'], 'Go to the next line of the script', False),
    'next_open': ('Next line to record', None, ['Ctrl+Shift+Down'], 'Go to the next line of the script that has no kept clip',
                  False),
    'again': ('Read the line again', None, ['F8'], 'Record the script line just read once more. Its take stays, so you can '
                                                    'choose between them', False),
    'hands_free': ('Hands-free reading...', None, ['Ctrl+Shift+H'], 'Go to the next line, end a take after a pause, and '
                                                                     'count in the next take, by themselves', False),
    # the program
    'settings': ('Settings...', 'settings', ['Ctrl+,'], 'Output folder, record key, FFmpeg and draft transcripts', False),
    'shortcuts': ('Keyboard shortcuts', None, ['F1'], 'List every shortcut', False),
    'check_for_updates': ('Check for updates', None, [], 'Open Voice Slate releases in your browser', False),
    'diagnostics': ('Export diagnostics...', None, [], 'Save a zip to attach to a bug report, with your folders and '
                                                       'speaker names hidden', False),
    'about': ('About...', None, [], 'Version, licence and credits', False),
    'quit': ('Quit', None, ['Ctrl+Q'], 'Close the recorder', False),
}


def shortcut_text(keys):
    return ' / '.join(QKeySequence(k).toString(QKeySequence.SequenceFormat.NativeText) for k in keys)


def key_problem(text):
    """Why a key cannot be the record key, in words the person can read, or '' when it can."""
    if hotkey.parse_key(text) is None:
        return tr('Use a function key such as F9, or a letter or number held with Ctrl or Alt.')
    wanted = QKeySequence(text)
    for name, (label, _, keys, _, _) in SPEC.items():
        if name != 'record' and any(QKeySequence(key) == wanted for key in keys):
            return tr('That key is already used for {command}.').format(command=tr(label).rstrip('.'))
    return ''


class Actions:
    """The window's QActions by name: `actions.cut`, `actions['cut']`."""

    def __init__(self, parent):
        self._items = {}
        for name, (text, icon, keys, tip, checkable) in SPEC.items():
            action = QAction(tr(text), parent)
            if icon:
                action.setIcon(icons.icon(icon))
            if keys:
                action.setShortcuts([QKeySequence(k) for k in keys])
            action.setToolTip(f'{tr(tip)} ({shortcut_text(keys)})' if keys else tr(tip))
            action.setStatusTip(tr(tip))
            action.setCheckable(checkable)
            action.setObjectName(name)
            parent.addAction(action)                  # shortcuts work even when a button is hidden or collapsed
            self._items[name] = action

    def set_record_key(self, text):
        """Make `text` the key of the Record command."""
        _, _, _, tip, _ = SPEC['record']
        action = self._items['record']
        action.setShortcut(QKeySequence(text))
        action.setToolTip(f'{tr(tip)} ({text})')

    def __getattr__(self, name):
        try:
            return self._items[name]
        except KeyError:
            raise AttributeError(name) from None

    def __getitem__(self, name):
        return self._items[name]

    def __iter__(self):
        return iter(self._items.values())

    def names(self):
        return list(self._items)
