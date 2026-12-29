"""The right panel: the clip's text fields, the processing chain, the measurements, the script, and the Keep checklist."""
import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QScrollArea, QSizePolicy, QSlider, QSpacerItem, QStackedWidget, QWidget)

from .. import audio_core as ac
from .. import clean
from ..core import analysis
from ..core import chain as chain_mod
from ..core import reading
from ..i18n import tr
from ..session.workspace import kept_total, reading_of
from ..store import ADULT_STATEMENTS, LABEL_MAX
from . import theme
from .library import reading_said
from .palette import PALETTE, color
from .widgets import (Segmented, Switch, button, caption, card, chip, clear_layout, flow, format_total, hbox, label,
                      lay_out_now, set_chip, vbox)


# ---- the Clip page ----------------------------------------------------------------------------------------------------

def transcript_state(take):
    """The chip beside the transcript: what kind of text it is and whether it needs a second look."""
    if take.draft_request is not None:
        return 'Drafting...', 'violet'
    text = take.meta['transcript'].strip()
    if take.needs_transcript_review:
        return 'Check after cuts', 'amber'
    draft = str(take.meta.get('draft_text') or '').strip()
    if draft and text == draft:
        return 'Draft: check it', 'amber'
    line = take.meta.get('script_line')
    check = reading_of(take)
    if check is not None and text == line.strip():
        return ('Read as written', 'green') if not reading.differences(check) else ('From script: check it', 'amber')
    if line and text == line.strip():
        return 'From script', 'violet'
    return '', None


READING_COLOURS = {'changed': 'amber', 'missed': 'red', 'added': 'accent'}
# The two optional statements beside the permission (store.ADULT_STATEMENTS), in the order they are shown: the whole of each,
# for its tooltip and a screen reader, and the few words that follow STATEMENT_HEAD on the card.
STATEMENT_WORDS = dict(zip(ADULT_STATEMENTS, (
    'Optional: the speaker agrees to this voice being used for adult (18+) content',
    'Optional: the speaker confirms they are 18 or older')))
STATEMENT_HEAD = 'Optional, for adult (18+) content:'
STATEMENT_SHORT = dict(zip(ADULT_STATEMENTS, ('The speaker agrees', 'They are 18 or older')))
STATEMENT_TIP = ('Off unless ticked, and never remembered. An app with 18+ content uses a voice made from this clip only '
                 'when both are ticked')


def reading_html(check):
    """The script line with the places that differ marked: another word was heard, a word was missed, a word was added."""
    parts = []
    for word in check.words:
        text = html.escape(word.text)
        if word.state == 'same':
            parts.append(text)
            continue
        colour = PALETTE[READING_COLOURS[word.state]]
        if word.state == 'changed':
            heard = tr('heard: {word}').format(word=html.escape(word.heard))
            text = f'{text} <span style="color:{PALETTE["muted"]}">({heard})</span>'
        elif word.state == 'missed':
            text = f'<s>{text}</s>'
        else:
            text = f'[{text}]'
        parts.append(f'<span style="color:{colour}">{text}</span>')
    return ' '.join(parts)


class ClipPage(QWidget):
    """The transcript and the statements that go with the clip. Typing writes to the take as it happens."""

    suggestRequested = Signal()
    copyRequested = Signal(str)

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self._loading = False
        layout = vbox(self, spacing=8)
        self.name_edit = QLineEdit()                    # no caption of its own: the page has no room to spare
        self.name_edit.setAccessibleName('Label')
        self.name_edit.setPlaceholderText('Name this take (optional)')
        self.name_edit.setToolTip('A label for this take. It is shown in the list, and the filter box above the list '
                                  'searches it (F2)')
        self.name_edit.setMaxLength(LABEL_MAX)
        self.name_edit.textEdited.connect(lambda text: self._write(label=text))
        top = hbox(spacing=8)
        top.addWidget(self.name_edit, 1)
        self.purpose = QComboBox()
        self.purpose.setAccessibleName('What this take is for')
        self.purpose.setToolTip('What this take is for. It sets how long the clip can be and how it is kept')
        for rules in ac.PURPOSES.values():
            self.purpose.addItem(rules.name, rules.key)
        self.purpose.activated.connect(lambda i: self._write(purpose=self.purpose.itemData(i)))
        top.addWidget(self.purpose)
        layout.addLayout(top)
        head = hbox(spacing=8)
        head.addWidget(caption('Transcript'))
        head.addStretch(1)
        self.state = chip('', 'amber')
        self.state.hide()
        head.addWidget(self.state, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(head)
        self.transcript = QPlainTextEdit()
        self.transcript.setAccessibleName('Transcript')
        self.transcript.setPlaceholderText('What is said in the clip, word for word.')
        self.transcript.setFixedHeight(84)
        self.transcript.setTabChangesFocus(True)
        self.transcript.textChanged.connect(self._transcript_edited)
        layout.addWidget(self.transcript)
        row = hbox(spacing=8)
        self.suggest = button('Suggest from audio', None, 'mic',
                              'Draft the transcript from the clip with the optional speech recognizer (see Settings)')
        self.suggest.clicked.connect(self.suggestRequested)
        row.addWidget(self.suggest)
        row.addStretch(1)
        self.counter = label('0 / 600', 'dim')
        row.addWidget(self.counter)
        layout.addLayout(row)
        self.reading = QFrame()
        self.reading.setObjectName('card')
        box = vbox(self.reading, (10, 8, 10, 8), 4)
        self.reading_title = label('', size=12, weight=QFont.Weight.DemiBold)
        box.addWidget(self.reading_title)
        self.reading_text = label('', wrap=True)
        self.reading_text.setTextFormat(Qt.TextFormat.RichText)
        self.reading_text.setToolTip('Amber: another word was heard. Red: a word was not heard. Violet: a word was heard that '
                                     'is not in the script. The recognizer can be wrong too, so listen')
        box.addWidget(self.reading_text)
        self.use_heard = button('Use what was heard as the transcript', 'link', None,
                                'For when the words spoken are the ones to keep, not the ones in the script')
        self.use_heard.clicked.connect(self.session.workspace.use_what_was_heard)
        box.addWidget(self.use_heard, 0, Qt.AlignmentFlag.AlignLeft)
        self.reading.hide()
        layout.addWidget(self.reading)
        layout.addSpacing(4)
        self.origin = self._field(layout, 'Origin', 'Where the recording came from', 'origin')
        self.allowed = self._field(layout, 'Allowed use', 'What the voice may be used for', 'allowed_use')
        self.source_url = self._field(layout, 'Source URL (optional)', 'A link to the original, if there is one',
                                      'source_url')
        layout.addSpacing(4)
        row = flow(spacing=4)                                   # two lines when a translation is too wide for one
        self.copy_text = button('Copy transcript', 'ghost', 'copy')
        self.copy_text.clicked.connect(lambda: self.copyRequested.emit('transcript'))
        self.copy_path = button('Copy file path', 'ghost', 'copy', 'The kept WAV file')
        self.copy_path.clicked.connect(lambda: self.copyRequested.emit('path'))
        row.addWidget(self.copy_text)
        row.addWidget(self.copy_path)
        layout.addLayout(row)
        layout.addStretch(1)

    def _field(self, layout, name, placeholder, key):
        layout.addWidget(caption(name))
        edit = QLineEdit()
        edit.setAccessibleName(name)
        edit.setPlaceholderText(placeholder)
        edit.textEdited.connect(lambda text: self._write(**{key: text}))
        layout.addWidget(edit)
        return edit

    def _write(self, **fields):
        if not self._loading:
            self.session.workspace.set_meta(**fields)

    def _transcript_edited(self):
        self._write(transcript=self.transcript.toPlainText())
        self._count()

    def _count(self):
        n = len(self.transcript.toPlainText().strip())
        self.counter.setText(f'{n} / {ac.TRANSCRIPT_MAX}')
        ok = ac.TRANSCRIPT_MIN <= n <= ac.TRANSCRIPT_MAX
        self.counter.setStyleSheet('' if ok or n == 0 else f'color: {PALETTE["amber"]};')

    def refresh(self):
        take = self.session.current
        self.setEnabled(take is not None)
        self._loading = True
        meta = take.meta if take is not None else {}
        self.purpose.setCurrentIndex(self.purpose.findData(ac.purpose_of(meta.get('purpose')).key))
        for edit, key in ((self.origin, 'origin'), (self.allowed, 'allowed_use'), (self.source_url, 'source_url')):
            value = str(meta.get(key) or '')
            if edit.text() != value:
                edit.setText(value)
        name = str(meta.get('label') or '')
        if self.name_edit.text() != name:
            self.name_edit.setText(name)
        value = str(meta.get('transcript') or '')
        if self.transcript.toPlainText() != value:
            self.transcript.setPlainText(value)
        self._loading = False
        self._count()
        text, kind = transcript_state(take) if take is not None else ('', None)
        set_chip(self.state, text, kind)
        self.copy_path.setEnabled(take is not None and take.export_path is not None)
        self.copy_text.setEnabled(take is not None and bool(value.strip()))
        self.suggest.setEnabled(take is not None and take.draft_request is None)
        self._refresh_reading(take)

    def _refresh_reading(self, take):
        check = reading_of(take) if take is not None else None
        self.reading.setVisible(check is not None)
        if check is not None:
            count = reading.differences(check)
            self.reading_title.setText(reading_said(count))
            self.reading_text.setText(reading_html(check))
            self.reading_text.setVisible(bool(count))
            heard = str(take.meta.get('draft_text') or '').strip()
            self.use_heard.setVisible(bool(count) and take.meta['transcript'].strip() != heard)


# ---- the Process page -------------------------------------------------------------------------------------------------

class StepCard(QFrame):
    """One processing step: a title, what it does, a switch, and the controls that belong to it."""

    def __init__(self, title, blurb, switch=True, parent=None):
        super().__init__(parent)
        self.setObjectName('card')
        self.title = title
        layout = vbox(self, (14, 11, 14, 11), 6)
        head = hbox(spacing=8)
        head.addWidget(label(title, size=13, weight=QFont.Weight.DemiBold))
        head.addStretch(1)
        self.value = QLabel()
        self.value.setFont(theme.mono_font(10))
        self.value.setProperty('role', 'muted')
        head.addWidget(self.value)
        self.switch = Switch()
        self.switch.setAccessibleName(title)
        self.switch.setVisible(switch)
        head.addWidget(self.switch)
        layout.addLayout(head)
        self.blurb = label(blurb, 'muted', wrap=True)
        layout.addWidget(self.blurb)
        self.body = vbox(spacing=6)
        layout.addLayout(self.body)

    def add_slider(self, low, high, scale=1):
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setAccessibleName(self.title)
        slider.setRange(round(low * scale), round(high * scale))
        self.body.addWidget(slider)
        return slider

    def add_note(self, text, kind='amber'):
        note = chip(text, kind)
        note.setWordWrap(True)                              # a long message wraps inside the card instead of widening it
        note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.body.addWidget(note)
        return note


def quiet(widget, set_value, value):
    """Set a control from the take without it telling anyone it changed."""
    widget.blockSignals(True)
    set_value(value)
    widget.blockSignals(False)


class ProcessPage(QWidget):
    """The processing chain: each step is a card bound to the take's recipe, and every change is one undo step."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        layout = vbox(self, spacing=10)
        lo, hi = chain_mod.LIMITS[('highpass', 'hz')]
        self.hp = StepCard('High-pass filter', 'Removes room rumble and desk thumps below the cutoff.')
        self.hp_slider = self.hp.add_slider(lo, hi)
        self.hp.switch.toggled.connect(lambda on: self._set('highpass', tr('High-pass on' if on else 'High-pass off'),
                                                            enabled=on))
        self.hp_slider.valueChanged.connect(
            lambda v: self._set('highpass', tr('High-pass {hz} Hz').format(hz=v), merge='highpass.hz', hz=float(v)))
        layout.addWidget(self.hp)

        self.hum = StepCard('Hum filter', 'Notches mains hum and its harmonics. The Check tab says if hum was found.')
        self.hum_region = Segmented(['50 Hz', '60 Hz'], 1)
        self.hum_region.setAccessibleName('Mains frequency')
        self.hum.body.addWidget(self.hum_region)
        self.hum.switch.toggled.connect(lambda on: self._set('hum', tr('Hum filter on' if on else 'Hum filter off'),
                                                             enabled=on))
        self.hum_region.currentChanged.connect(
            lambda i: self._set('hum', tr('Hum filter {hz} Hz').format(hz=(50, 60)[i]), hz=float((50, 60)[i])))
        layout.addWidget(self.hum)

        lo, hi = chain_mod.LIMITS[('denoise', 'nf')]
        self.denoise = StepCard('Noise reduction', 'Reduces steady background noise with FFmpeg (afftdn). Best about 5 dB '
                                                   'above the noise floor; higher values change the voice.')
        self.denoise_slider = self.denoise.add_slider(lo, hi)
        self.denoise_fit = button('Set from this clip', None, None, 'Measure the noise of this clip and set the noise floor '
                                                                    'about 5 dB above it')
        self.denoise_fit.clicked.connect(lambda: self.session.editor.fit_denoise())
        self.denoise.body.addWidget(self.denoise_fit, 0, Qt.AlignmentFlag.AlignLeft)
        self.denoise_note = self.denoise.add_note('Voice identity is not checked. Listen first.')
        self.denoise.switch.toggled.connect(self.session.editor.set_denoise)
        self.denoise_slider.valueChanged.connect(
            lambda v: self._set('denoise', tr('Noise floor {db} dB').format(db=v), merge='denoise.nf', nf=float(v)))
        layout.addWidget(self.denoise)

        lo, hi = chain_mod.LIMITS[('level', 'gain_db')]
        self.level = StepCard('Level', tr('Gain for the whole clip. Normalize puts the speech at {target} dB RMS.').format(
            target=f'{ac.TARGET_VOICED_DB:.0f}'), switch=False)
        self.gain_slider = self.level.add_slider(lo, hi, 10)
        self.gain_slider.valueChanged.connect(
            lambda v: self._set('level', tr('Gain {gain} dB').format(gain=f'{v / 10:+.1f}'), merge='level.gain',
                                gain_db=v / 10))
        row = hbox(spacing=6)
        self.normalize = button('Normalize', None, None, 'Set the gain so the speech sits at the target level')
        self.normalize.clicked.connect(lambda: self.session.editor.normalize_level())
        self.reset = button('Reset', 'ghost', None, 'Back to the recorded level')
        self.reset.clicked.connect(self.session.editor.reset_level)
        row.addWidget(self.normalize)
        row.addWidget(self.reset)
        row.addStretch(1)
        self.level.body.addLayout(row)
        layout.addWidget(self.level)

        lo, hi = chain_mod.LIMITS[('limiter', 'ceiling_db')]
        self.limiter = StepCard('Peak limiter', 'Catches a pop or a loud peak so Normalize can bring the speech up '
                                                'without clipping.')
        self.ceiling_slider = self.limiter.add_slider(lo, hi, 10)
        self.limiter.switch.toggled.connect(lambda on: self._set('limiter', tr('Limiter on' if on else 'Limiter off'),
                                                                 enabled=on))
        self.ceiling_slider.valueChanged.connect(
            lambda v: self._set('limiter', tr('Ceiling {db} dB').format(db=f'{v / 10:.1f}'), merge='limiter.ceiling',
                                ceiling_db=v / 10))
        layout.addWidget(self.limiter)

        self.fade = StepCard('Join fade', 'A short crossfade where two parts meet after a cut, so the join does not click.',
                             switch=False)
        self.fade_slider = self.fade.add_slider(0, ac.MAX_FADE_MS)
        self.fade_slider.valueChanged.connect(lambda v: self.session.editor.set_fade_ms(v))
        layout.addWidget(self.fade)

        layout.addWidget(label('Order:  cuts, silence and fades  →  filters  →  noise  →  level  →  limiter  →  export',
                               'dim', wrap=True))
        layout.addSpacing(2)
        layout.addWidget(caption('History'))
        self.history = QListWidget()
        self.history.setAccessibleName('History of changes')
        self.history.setFixedHeight(150)
        self.history.itemClicked.connect(lambda item: self.session.editor.jump_to(self.history.row(item)))
        layout.addWidget(self.history)
        layout.addWidget(label('Click a step to go back to it. Ctrl+Z undoes, Ctrl+Y redoes.', 'dim', wrap=True))
        layout.addStretch(1)

    def _set(self, section, text, merge=None, **values):
        self.session.editor.set_chain(section, text, merge, **values)

    def refresh(self):
        take = self.session.current
        self.setEnabled(take is not None)
        if take is None:
            return
        history = take.history
        chain = history.chain
        hp, hum, nr, level, lim = chain['highpass'], chain['hum'], chain['denoise'], chain['level'], chain['limiter']
        quiet(self.hp.switch, self.hp.switch.setChecked, hp['enabled'])
        quiet(self.hp_slider, self.hp_slider.setValue, round(hp['hz']))
        self.hp_slider.setEnabled(hp['enabled'])
        self.hp.value.setText(f"{hp['hz']:.0f} Hz")
        quiet(self.hum.switch, self.hum.switch.setChecked, hum['enabled'])
        quiet(self.hum_region, self.hum_region.set_current, 0 if round(hum['hz']) == 50 else 1)
        self.hum_region.setEnabled(hum['enabled'])
        self.hum.value.setText(f"{hum['hz']:.0f} Hz")
        have_ffmpeg = clean.available()
        quiet(self.denoise.switch, self.denoise.switch.setChecked, nr['enabled'])
        quiet(self.denoise_slider, self.denoise_slider.setValue, round(nr['nf']))
        self.denoise_slider.setEnabled(nr['enabled'])
        self.denoise.switch.setEnabled(have_ffmpeg or nr['enabled'])
        self.denoise_fit.setEnabled(have_ffmpeg)
        self.denoise.value.setText(f"{nr['nf']:.0f} dB")
        set_chip(self.denoise_note, 'Voice identity is not checked. Listen first.' if have_ffmpeg else
                 'FFmpeg was not found. Install it or set its path in Settings.', 'amber')
        quiet(self.gain_slider, self.gain_slider.setValue, round(level['gain_db'] * 10))
        self.level.value.setText(f"{level['gain_db']:+.1f} dB")
        quiet(self.limiter.switch, self.limiter.switch.setChecked, lim['enabled'])
        quiet(self.ceiling_slider, self.ceiling_slider.setValue, round(lim['ceiling_db'] * 10))
        self.ceiling_slider.setEnabled(lim['enabled'])
        self.limiter.value.setText(f"{lim['ceiling_db']:.1f} dB")
        quiet(self.fade_slider, self.fade_slider.setValue, round(history.fade_ms))
        self.fade.value.setText(f'{history.fade_ms:.0f} ms')
        self._refresh_history(history)

    def _refresh_history(self, history):
        self.history.blockSignals(True)
        self.history.clear()
        for i, text in enumerate([tr('Beginning')] + history.steps):        # not "Start", which is a button's word
            item = QListWidgetItem(text)
            if i > history.position:
                item.setForeground(color('dim'))
                item.setToolTip(tr('Undone. Click to redo up to here.'))
            self.history.addItem(item)
        self.history.setCurrentRow(history.position)
        self.history.scrollToItem(self.history.currentItem())
        self.history.blockSignals(False)


# ---- the Check page ---------------------------------------------------------------------------------------------------

STATUS_COLOURS = {'ok': 'green', 'warn': 'amber', 'bad': 'red', 'info': 'muted'}
STATUS_WORDS = {'ok': 'Good', 'warn': 'Worth a look', 'bad': 'Problem', 'info': 'Note'}       # what a coloured dot means, read out
ACX_CEILING_DB = -3.5           # the limiter ceiling to suggest: under ACX's -3 dB, as an MP3 made from the clip can peak higher


def delivery_rows(delivery):
    """The Check rows of an Audition against ACX's limits for an audiobook (analysis.Delivery), in the language in use.
    A limit that is not met is worth a look and never a problem: it is advice, and Keep does not ask for it."""
    low, high = analysis.ACX_RMS_DB
    level = tr('ACX asks for {low} to {high} dB RMS, measured over the whole file with its pauses.').format(
        low=f'{low:g}', high=f'{high:g}')
    if not delivery.level_ok:
        gain = f'{abs((low + high) / 2 - delivery.rms_db):.1f}'
        level += ' ' + (tr('Raise the Level in Process by about {gain} dB to reach the middle of that range.')
                        if delivery.rms_db < low else
                        tr('Lower the Level in Process by about {gain} dB to reach the middle of that range.')).format(gain=gain)
    peak = tr('ACX asks for peaks no higher than {peak} dB.').format(peak=f'{analysis.ACX_PEAK_DB:g}')
    if not delivery.peak_ok:
        peak += ' ' + tr('Turn on the Peak limiter in Process with its ceiling at {ceiling} dB: a little lower, because an '
                         'MP3 made from the clip can peak higher.').format(ceiling=f'{ACX_CEILING_DB:g}')
    noise = tr('ACX asks for a noise floor no higher than {noise} dB RMS. Here it is the quietest half second of the '
               'clip.').format(noise=f'{analysis.ACX_NOISE_DB:g}')
    if delivery.noise_db is None:
        noise += ' ' + tr('The clip has no half second without digital silence to read it from.')
    elif not delivery.noise_ok:
        noise += ' ' + tr('Noise reduction in Process lowers it, and so does less gain. A quieter room lowers it most.')
    return [
        analysis.Check('acx_level', tr('Level (RMS)'), f'{delivery.rms_db:.1f} dB RMS',
                       'ok' if delivery.level_ok else 'warn', level),
        analysis.Check('acx_peak', tr('Peak'), f'{delivery.peak_db:.1f} dBFS', 'ok' if delivery.peak_ok else 'warn', peak),
        analysis.Check('acx_noise', tr('Noise floor'),
                       tr('not measured') if delivery.noise_db is None else f'{delivery.noise_db:.1f} dB RMS',
                       'info' if delivery.noise_db is None else 'ok' if delivery.noise_ok else 'warn', noise),
    ]


class AutoCard(QFrame):
    """Auto analyze and Auto fix: what could be better about the clip, in plain words, and what fixing it would do.
    Once asked, it follows the clip as it is edited; after an Auto fix it also says what was done."""

    analyzeRequested = Signal()
    fixRequested = Signal()

    INTRO = ('Measures the clip and says in plain words what could be better. Auto fix then repairs what it safely can, '
             'as one step that Undo takes back. The recording itself is never changed.')

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setObjectName('card')
        self._signature = None
        layout = vbox(self, (14, 12, 14, 12), 8)
        head = hbox(spacing=8)
        head.addWidget(label('Auto analyze', size=13, weight=QFont.Weight.DemiBold))
        head.addStretch(1)
        self.verdict = chip('', 'gray')
        head.addWidget(self.verdict)
        layout.addLayout(head)
        row = flow(spacing=8)               # above the findings, so the buttons never scroll away; two lines if need be
        self.analyze = button('Auto analyze', None, 'analyze', 'Measure the clip and say what could be better')
        self.fix = button('Auto fix', 'primary', 'wand', 'Repair what Auto analyze finds, as one undo step')
        self.analyze.clicked.connect(self.analyzeRequested)
        self.fix.clicked.connect(self.fixRequested)
        row.addWidget(self.analyze)
        row.addWidget(self.fix)
        layout.addLayout(row)
        self.body = vbox(spacing=8)
        layout.addLayout(self.body)

    # ---- the pieces ----

    @staticmethod
    def _finding(finding):
        box = vbox(spacing=2)
        head = hbox(spacing=8)
        dot = QLabel('●')
        dot.setAccessibleName(tr(STATUS_WORDS[finding.status]))
        dot.setStyleSheet(f'color: {PALETTE[STATUS_COLOURS[finding.status]]}; font-size: 12px;')
        head.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(label(finding.title, size=13, weight=QFont.Weight.DemiBold), 1)
        box.addLayout(head)
        box.addWidget(label(finding.detail, 'muted', wrap=True))
        if finding.fix:
            fix = label(tr('Auto fix: {fix}').format(fix=finding.fix), wrap=True)
            fix.setStyleSheet(f'color: {PALETTE["accent"]};')
            box.addWidget(fix)
        return box

    @staticmethod
    def _change(change):
        """One Check row that changes: its name and "before → after", on one line if they fit and on two if they do not."""
        text = f'{change.before}  →  {change.after}'
        short = len(text) <= 26
        value = QLabel(text)
        value.setFont(theme.mono_font(11))
        value.setWordWrap(not short)
        if not change.improved:
            value.setStyleSheet(f'color: {PALETTE["amber"]};')
        name = label(change.label, 'muted')
        if short:
            row = hbox(spacing=8)
            row.addWidget(name, 1)
            row.addWidget(value)
            return row
        box = vbox(spacing=1)
        box.addWidget(name)
        box.addWidget(value)
        return box

    def _changes(self, heading, changes):
        if not changes:
            return
        self.body.addWidget(caption(heading))
        for change in changes:
            self.body.addLayout(self._change(change))

    def _done(self, done):
        self.body.addWidget(caption('Auto fix did'))
        for step in done.steps:
            mark = label(f'✓  {step}', wrap=True)
            self.body.addWidget(mark)
        self._changes(tr('Before and after'), done.changes)

    # ---- drawing ----

    def refresh(self):
        session = self.session
        take, advisor = session.current, session.advisor
        advice, done = advisor.advice(take), advisor.done(take)
        watching = advisor.watching(take)
        signature = (take.id if take is not None else None, watching, advice.key if advice else None,
                     done.key if done else None)
        if signature == self._signature:
            return
        self._signature = signature
        clear_layout(self.body)
        diagnosis = advice.diagnosis if advice is not None else None
        kind, text = '', ''
        if not watching:
            self.body.addWidget(label(self.INTRO, 'muted', wrap=True))
        elif advice is None:
            kind, text = 'violet', tr('Analyzing...')
            if done is not None:
                self._done(done)
        elif diagnosis is None:
            self.body.addWidget(label(tr('Could not analyze the clip: {error}').format(error=advice.error), 'muted',
                                      wrap=True))
        else:
            if done is not None:
                self._done(done)
                self.body.addWidget(caption('What is left'))
            problems = [f for f in diagnosis.findings if f.status != 'ok']
            kind = 'green' if not problems else 'red' if any(f.status == 'bad' for f in problems) else 'amber'
            text = 'Nothing to fix' if not problems else tr('{count} to look at').format(count=len(problems))
            for finding in diagnosis.findings:
                self.body.addLayout(self._finding(finding))
            if diagnosis.has_fixes:
                self._changes(tr('Auto fix will change'), diagnosis.changes)
        set_chip(self.verdict, text, kind or None)
        self.setEnabled(take is not None)
        repairable = diagnosis is None or diagnosis.has_fixes
        self.fix.setEnabled(take is not None and repairable)
        self.fix.setToolTip(tr('Repair what Auto analyze finds, as one undo step' if repairable
                               else 'There is nothing Auto fix can change'))


class CheckPage(QWidget):
    """What was measured on the clip as Keep will write it, each with a verdict and what it means."""

    autoAnalyzeRequested = Signal()
    autoFixRequested = Signal()

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self._signature = None
        layout = vbox(self, spacing=8)
        self.auto = AutoCard(session)
        self.auto.analyzeRequested.connect(self.autoAnalyzeRequested)
        self.auto.fixRequested.connect(self.autoFixRequested)
        layout.addWidget(self.auto)
        layout.addWidget(label('Measured on the edited clip, exactly as Keep will write it.', 'muted', wrap=True))
        self.holder = QWidget()
        self.rows = vbox(self.holder, spacing=6)
        layout.addWidget(self.holder)
        layout.addStretch(1)

    def refresh(self, derived):
        signature = (derived.key if derived is not None else None, derived.error if derived is not None else None)
        if signature == self._signature:
            return
        self._signature = signature
        clear_layout(self.rows)
        if derived is None:
            self.rows.addWidget(label('Measuring...', 'dim'))
        elif derived.report is None:
            self.rows.addWidget(label(tr('Could not measure the clip: {error}').format(error=derived.error), 'muted',
                                      wrap=True))
        else:
            for row in derived.report:
                self.rows.addWidget(self._row(row))
            if derived.delivery is not None:
                self.rows.addWidget(caption('Audiobook delivery (ACX)'))
                self.rows.addWidget(label('Advice for an audiobook: the limits ACX gives in its audio submission '
                                          'requirements (help.acx.com, April 2026). They never stop Keep.', 'muted', wrap=True))
                for row in delivery_rows(derived.delivery):
                    self.rows.addWidget(self._row(row))

    VALUE_BESIDE = 22               # a value longer than this many characters goes under the name, so the row never widens the tab

    @classmethod
    def _row(cls, row):
        box = card()
        layout = vbox(box, (12, 9, 12, 9), 3)
        head = hbox(spacing=8)
        dot = QLabel('●')
        dot.setAccessibleName(tr(STATUS_WORDS[row.status]))
        dot.setStyleSheet(f'color: {PALETTE[STATUS_COLOURS[row.status]]}; font-size: 12px;')
        head.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        name = label(row.label, size=13, weight=QFont.Weight.DemiBold, wrap=True)       # under itself beside a long value
        head.addWidget(name, 1)
        value = QLabel(row.value)
        value.setFont(theme.mono_font(11))
        beside = len(row.value) <= cls.VALUE_BESIDE
        if beside:
            head.addWidget(value, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(head)
        if not beside:                      # "60 Hz, 46 dB au-dessus de son voisinage" is wider than the panel allows
            value.setWordWrap(True)
            under = hbox(spacing=8)
            under.addSpacing(dot.sizeHint().width())
            under.addWidget(value, 1)
            layout.addLayout(under)
        layout.addWidget(label(row.hint, 'dim', size=11, wrap=True))
        return box


# ---- the Script page --------------------------------------------------------------------------------------------------

class ScriptPage(QWidget):
    """Every line of the script, how many takes it has and how far it has got: click a line to go to it."""

    loadRequested = Signal()
    showTakesRequested = Signal()

    MARKS = (('kept', '✓'), ('recorded', '●'), ('open', '○'))

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        layout = vbox(self, spacing=8)
        self.summary = label('', 'muted', wrap=True)
        layout.addWidget(self.summary)
        self.lines = QListWidget()
        self.lines.setAccessibleName('The lines of the script')
        self.lines.setAccessibleDescription('Each line, with whether it has a kept clip. Choose a line to go to it')
        self.lines.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.lines.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)      # it takes what is left
        self.lines.setMinimumHeight(96)                                     # and with less than this the page scrolls
        self.lines.itemClicked.connect(lambda item: self.session.script.go_to(self.lines.row(item)))
        self.lines.itemActivated.connect(lambda item: self.session.script.go_to(self.lines.row(item)))
        layout.addWidget(self.lines, 1)
        row = hbox(spacing=8)                   # two rows: three buttons do not fit side by side in the narrow tab
        self.next = button('Next line to record', None, None, 'Go to the next line that has no kept clip (Ctrl+Shift+Down)')
        self.next.clicked.connect(self._next)
        row.addWidget(self.next)
        self.show_takes = button('Show its takes', 'ghost', None, 'List only the takes of the current line, to choose between '
                                                                  'them')
        self.show_takes.clicked.connect(self.showTakesRequested)
        row.addWidget(self.show_takes)
        row.addStretch(1)
        layout.addLayout(row)
        row = hbox(spacing=8)
        self.load = button('Load script...', 'ghost', None, 'Read prompts from a text file, one line per take')
        self.load.clicked.connect(self.loadRequested)
        row.addWidget(self.load)
        row.addStretch(1)
        layout.addLayout(row)

    def _next(self):
        session = self.session
        if not session.script.go_to_next(session.workspace.takes):
            session.bus.status('Every line of the script has a kept clip.')

    @staticmethod
    def _row(line):
        """The mark, the number, how many takes the line has when it has more than one, and the line."""
        mark = '✓' if line.kept else '●' if line.takes else '○'
        count = f'{line.takes}×  ' if line.takes > 1 else ''
        return f'{mark}  {line.number}.  {count}{line.text}'

    @staticmethod
    def _spoken(line):
        """The line as a screen reader says it, where the eye has the mark."""
        state = tr('Kept') if line.kept else tr('Recorded') if line.takes else tr('Not recorded yet')
        takes = f' {tr("{count} takes").format(count=line.takes)}.' if line.takes > 1 else ''
        return f'{state}.{takes} {line.number}. {line.text}'

    def refresh(self):
        session = self.session
        script = session.script
        progress = script.progress(session.workspace.takes)
        done = sum(1 for line in progress if line.kept)
        self.lines.blockSignals(True)
        self.lines.clear()
        for line in progress:
            item = QListWidgetItem(self._row(line))
            item.setToolTip(line.text)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, self._spoken(line))
            self.lines.addItem(item)
        if progress:
            self.lines.setCurrentRow(script.index)
            self.lines.scrollToItem(self.lines.currentItem())
        self.lines.blockSignals(False)
        lines = set(script.lines)
        seconds = kept_total([take for take in session.workspace.takes if take.meta.get('script_line') in lines])[1]
        self.summary.setText(tr('{done} of {total} lines ({percent}%) have a kept clip, {time} in all, for this speaker. '
                                '✓ kept, ● recorded, ○ not yet; 3× has three takes.')
                             .format(done=done, total=len(progress), percent=int(100 * done / len(progress)),
                                     time=format_total(seconds)) if progress else
                             tr('A script is a text file with one prompt on each line. Each take then gets a line as its '
                                'transcript, and this list shows how far you have got. Your place is remembered when you '
                                'close the program.'))
        self.lines.setVisible(bool(progress))
        self.next.setVisible(bool(progress))
        self.show_takes.setVisible(bool(progress))


# ---- the Keep checklist -----------------------------------------------------------------------------------------------

GLYPHS = {'ok': ('✓', 'green'), 'todo': ('○', 'dim'), 'bad': ('✕', 'red'), 'advice': ('!', 'amber')}
SHORT_LINES = 2                     # how many things to do the Keep card lists in a short window; the rest fold into a line
GLYPH_WORDS = {'ok': 'Done', 'todo': 'Still to do', 'bad': 'Problem', 'advice': 'Advice'}


def step_text(step, rules):
    """The checklist line for a rule: what is met, or what is still to do. `rules` is the purpose of the take."""
    key, detail = step.key, step.detail
    if key == 'length':
        if detail == 'measuring...':
            return tr('Measuring the clip...')
        allowed = tr('{low} to {high} s').format(low=f'{rules.min_seconds:g}', high=f'{rules.max_seconds:g}')
        text = 'Length {detail}  ({allowed})' if step.done else 'Length {detail}: this purpose needs {allowed}'
        return tr(text).format(detail=detail, allowed=allowed)
    if key == 'audible':
        if step.done:
            return tr('Not silent')
        return tr('Measuring the clip...') if detail == 'measuring...' else \
            tr('Silent ({detail}): there is nothing to keep').format(detail=detail)
    if key == 'transcript':
        text = 'Transcript, {detail}' if step.done else 'Transcript must be {low} to {high} characters ({detail})'
        return tr(text).format(low=ac.TRANSCRIPT_MIN, high=ac.TRANSCRIPT_MAX, detail=detail)
    if key == 'checked':
        return tr('Transcript matches the kept words' if step.done else 'Check that the transcript still matches the words kept')
    if key == 'origin':
        return tr('Origin entered' if step.done else 'Enter the origin: where the recording came from')
    if key == 'allowed_use':
        return tr('Allowed use entered' if step.done else 'Enter the allowed use')
    if key == 'release':
        return detail
    return tr('Permission confirmed' if step.done else 'Tick the box below to confirm the permission')


class ReadyCard(QFrame):
    """"Ready to keep?": what is still to do, advice that does not block, the permission box with the two optional 18+
    statements that rest on it, and the Keep, Re-record and Discard buttons. Always visible, so nothing is learned from a
    dialog after pressing Keep, and every statement about the voice is made in one place, right beside the button it is for,
    however small the window is. The checks that already pass are folded into one line
    that opens the full list."""

    STATEMENT = ('I have the right to use this voice for the allowed use stated: it is my own voice, or the speaker has '
                 'given permission.')

    keepRequested = Signal()
    rerecordRequested = Signal()
    discardRequested = Signal()
    folderRequested = Signal()
    confirmRequested = Signal()

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setObjectName('card')
        self.expanded = False
        self.short = False                  # a short window: the notes fold away with the passed checks
        self._signature = None
        self._derived = None
        self._loading = False
        layout = vbox(self, (16, 13, 16, 12), 7)
        head = hbox(spacing=8)
        head.addWidget(label('Ready to keep?', size=14, weight=QFont.Weight.DemiBold))
        head.addStretch(1)
        self.verdict = chip('', 'red')
        head.addWidget(self.verdict)
        layout.addLayout(head)
        self.rows = vbox(spacing=6)
        layout.addLayout(self.rows)
        self.gap = QSpacerItem(0, 4)
        layout.addItem(self.gap)
        statement = hbox(spacing=10)
        self.consent = QCheckBox()
        self.consent.setStyleSheet('QCheckBox { spacing: 0; }')     # its words are beside it, in line with those below
        self.consent.setAccessibleName(self.STATEMENT)
        self.consent.setToolTip('Required before a clip can be kept. It is never remembered')
        self.consent.toggled.connect(lambda on: self._stated(consent_confirmed=on))
        statement.addWidget(self.consent, 0, Qt.AlignmentFlag.AlignTop)
        statement.addWidget(label(self.STATEMENT, 'muted', size=12, wrap=True), 1)
        layout.addLayout(statement)
        layout.addWidget(label(STATEMENT_HEAD, 'muted', size=12))
        row = flow(spacing=12)                                  # two lines when a translation is too wide for one
        self.statements = {}
        for key, words in STATEMENT_WORDS.items():
            box = QCheckBox(STATEMENT_SHORT[key])
            box.setStyleSheet(f'QCheckBox {{ spacing: 8px; font-size: 12px; color: {PALETTE["muted"]}; }}')
            box.setAccessibleName(words)
            box.setToolTip(f'{tr(words)}. {tr(STATEMENT_TIP)}')
            box.toggled.connect(lambda on, key=key: self._stated(**{key: on}))
            row.addWidget(box)
            self.statements[key] = box
        layout.addLayout(row)
        self.keep = button('Keep clip     Ctrl+S', 'primary')
        self.keep.clicked.connect(self.keepRequested)
        layout.addWidget(self.keep)
        more = hbox(spacing=4)
        self.rerecord = button('Re-record', 'ghost', None, 'Move this take to the Recycle Bin and record again')
        self.discard = button('Discard', 'danger', None, 'Move this take to the Recycle Bin')
        self.open_folder = button('Open folder', 'ghost', None, 'Show the speaker folder in Explorer')
        self.rerecord.clicked.connect(self.rerecordRequested)
        self.discard.clicked.connect(self.discardRequested)
        self.open_folder.clicked.connect(self.folderRequested)
        for b in (self.rerecord, self.discard, self.open_folder):
            b.setStyleSheet('padding: 6px 3px;')            # longer words than English must fit the width of the card
            more.addWidget(b)
        layout.addLayout(more)

    @staticmethod
    def _keep_tip(take):
        return tr('Writes the {rate} kHz, {bits}-bit WAV and its sidecar').format(rate=f'{take.export_rate / 1000:g}',
                                                                                  bits=take.purpose.bit_depth)

    def _line(self, state, text, action=None):
        row = hbox(spacing=9)
        glyph, name = GLYPHS[state]
        mark = QLabel(glyph)
        mark.setAccessibleName(tr(GLYPH_WORDS[state]))
        mark.setFont(theme.ui_font(13, QFont.Weight.Bold))
        mark.setFixedWidth(16)
        mark.setStyleSheet(f'color: {PALETTE[name]};')
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        words = label(text, 'muted' if state in ('ok', 'todo') else None, wrap=True)
        row.addWidget(words, 1)
        if action is not None:
            row.addWidget(action, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _stated(self, **statement):
        if not self._loading:
            self.session.workspace.set_meta(**statement)

    def _toggle(self):
        self.expanded = not self.expanded
        self._signature = None
        self.refresh(self._derived)

    def set_short(self, short):
        if short != self.short:
            self.short = short
            self.layout().setContentsMargins(16, *((9, 16, 8) if short else (13, 16, 12)))
            self.layout().setSpacing(5 if short else 7)
            self.rows.setSpacing(4 if short else 6)
            self.gap.changeSize(0, 0 if short else 4)
            self.layout().invalidate()
            self._signature = None
            self.refresh(self._derived)

    def _folded_line(self, passed, notes=0, more=0):
        """One line standing in for the checks that pass and any notes folded with them, with a link that shows or hides
        them. In a short window it stands in for the things to do that are not listed too, and then says only those."""
        row = hbox(spacing=9)
        glyph, name = GLYPHS['todo' if more else 'ok']
        mark = QLabel(glyph)
        mark.setAccessibleName(tr(GLYPH_WORDS['todo' if more else 'ok']))
        mark.setFont(theme.ui_font(13, QFont.Weight.Bold))
        mark.setFixedWidth(16)
        mark.setStyleSheet(f'color: {PALETTE[name]};')
        row.addWidget(mark)
        if more:
            words = tr('{count} more to do').format(count=more)
        else:
            words = tr('{count} check passed' if passed == 1 else '{count} checks passed').format(count=passed)
            if notes:
                words += ', ' + tr('{count} note' if notes == 1 else '{count} notes').format(count=notes)
        row.addWidget(label(words, 'muted'))
        toggle = button('Hide' if self.expanded else 'Show', 'link')
        toggle.clicked.connect(self._toggle)
        row.addWidget(toggle)
        row.addStretch(1)
        return row

    def refresh(self, derived):
        take = self.session.current
        self.setEnabled(take is not None)
        self._derived = derived
        self._loading = True
        for key, box in {'consent_confirmed': self.consent, **self.statements}.items():
            box.setChecked(take is not None and take.meta.get(key) is True)
        self._loading = False
        readiness = self.session.workspace.readiness(derived)
        signature = (take.id if take else None, take.kept if take else None, self.expanded, self.short,
                     tuple(readiness.steps), tuple(readiness.advice), readiness.ready)
        if signature == self._signature:
            return
        self._signature = signature
        clear_layout(self.rows)
        passed = [step for step in readiness.steps if step.done]
        folded, shown = self.short and not self.expanded, {}
        for step in readiness.steps if self.expanded else [step for step in readiness.steps if not step.done]:
            if not (folded and step.key == 'permission'):       # its box is right below, and the room is needed
                shown.setdefault(step_text(step, take.purpose), step)       # two waiting on one measurement say it once
        more = max(len(shown) - SHORT_LINES, 0) if folded else 0
        for text, step in list(shown.items())[:len(shown) - more]:
            state = 'ok' if step.done else 'bad' if step.key in ('length', 'audible', 'release') \
                and step.detail != 'measuring...' else 'todo'
            action = None
            if step.key == 'checked' and not step.done:
                action = button('It matches', 'link')
                action.clicked.connect(self.confirmRequested)
            self.rows.addLayout(self._line(state, text, action))
        if passed or more or (folded and readiness.advice):
            self.rows.addLayout(self._folded_line(len(passed), len(readiness.advice) if folded else 0, more))
        for advice in () if folded else readiness.advice:
            self.rows.addLayout(self._line('advice', advice.text))
        blockers = sum(1 for step in readiness.steps if not step.done)
        set_chip(self.verdict, 'Ready' if readiness.ready else tr('{count} to fix').format(count=blockers),
                 'green' if readiness.ready else 'red')
        self.keep.setText(tr('Update kept clip     Ctrl+S' if take is not None and take.kept else 'Keep clip     Ctrl+S'))
        self.keep.setEnabled(readiness.ready)
        self.keep.setToolTip(self._keep_tip(take) if readiness.ready else tr('Fix the items above first'))
        self.discard.setEnabled(take is not None)
        self.rerecord.setEnabled(take is not None)
        lay_out_now(self)


# ---- while recording --------------------------------------------------------------------------------------------------

class RecordCard(QFrame):
    """Shown instead of the tabs while a take is being made: where it comes from and where it is saved."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setObjectName('card')
        layout = vbox(self, (16, 14, 16, 14), 8)
        layout.addWidget(caption('This take'))
        self.values = {}
        self.titles = []
        for key, name in (('device', tr('Device')), ('capture', tr('Capture')), ('pre_roll', tr('Pre-roll')),
                          ('tail', tr('Tail')), ('saved', tr('Saved to'))):
            row = hbox(spacing=10)
            title = label(name, 'dim')
            value = label('', wrap=True)
            row.addWidget(title, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(value, 1)
            layout.addLayout(row)
            self.values[key] = value
            self.titles.append(title)
        # as wide as the longest name in the window's language: "Enregistré dans" was cut to "Enregistré d" in 70 pixels
        for title in self.titles:
            title.ensurePolished()
        width = max(70, *(title.fontMetrics().horizontalAdvance(title.text()) + 2 for title in self.titles))
        for title in self.titles:
            title.setFixedWidth(width)
        layout.addSpacing(6)
        layout.addWidget(label('Editing opens when you stop. The take is written to disk as it records, so a crash does not '
                               'lose it, and the original is written at Stop.', 'muted', wrap=True))

    def refresh(self):
        info = self.session.capturing.info()
        workspace = self.session.workspace
        rate = f"{info['rate'] / 1000:g} kHz" if info['rate'] else tr('opens when recording starts')
        channels = f"  ·  {info['channels']} ch" if info['channels'] else ''
        self.values['device'].setText(info['device'] or tr('No device'))
        self.values['capture'].setText(rate + channels)
        self.values['pre_roll'].setText(tr('{seconds} s of the take are played first').format(seconds=f"{info['played']:.1f}")
                                        if info['played'] else
                                        tr('{seconds} s kept before Record').format(seconds=f"{info['pre_roll']:g}")
                                        if info['pre_roll'] else tr('none for system audio'))
        self.values['tail'].setText(tr('{seconds} s after Stop').format(seconds=f"{info['tail']:g}"))
        folder = f"{workspace.name_of(workspace.speaker) or tr('My voice')}\\masters\\"
        self.values['saved'].setText(tr('{folder} at Stop').format(folder=folder))


# ---- the panel --------------------------------------------------------------------------------------------------------

def scrolling(page, fill=False):
    """A page in its own scroll area, so it scrolls by its own height and never takes the height of a taller page, or of the
    card below it. `fill`: the page grows with the panel, for one with a list in it."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    holder = QWidget()
    inner = vbox(holder, (0, 0, 8, 0))
    inner.addWidget(page, 1 if fill else 0)
    if not fill:
        inner.addStretch(1)
    scroll.setWidget(holder)
    return scroll


SHORT_HEIGHT = 700                  # below this, the notes in the Keep card are folded to leave room for the fields
SHORT_HEIGHT_SCRIPT = 800           # and below this on the Script tab, to leave room for the lines of the script


class Inspector(QWidget):
    """Clip, Process and Check tabs over the Keep checklist; a plain "This take" card while recording; a short note when
    no take is open."""

    keepRequested = Signal()
    rerecordRequested = Signal()
    discardRequested = Signal()
    folderRequested = Signal()
    suggestRequested = Signal()
    copyRequested = Signal(str)
    confirmRequested = Signal()
    autoAnalyzeRequested = Signal()
    autoFixRequested = Signal()
    loadScriptRequested = Signal()
    showLineTakesRequested = Signal()

    REVIEW, RECORDING, IDLE = 0, 1, 2
    CLIP_TAB, PROCESS_TAB, CHECK_TAB, SCRIPT_TAB = 0, 1, 2, 3
    TABS = ['Clip', 'Process', 'Check', 'Script']

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self.setObjectName('inspector')
        self.setFixedWidth(372)
        self._mode = self.REVIEW
        outer = vbox(self)
        self.modes = QStackedWidget()
        outer.addWidget(self.modes)

        review = QWidget()
        layout = vbox(review, (16, 14, 16, 14), 12)
        self.tabs = Segmented(self.TABS)
        layout.addWidget(self.tabs)
        self.clip = ClipPage(session)
        self.process = ProcessPage(session)
        self.check = CheckPage(session)
        self.script = ScriptPage(session)
        self.script.loadRequested.connect(self.loadScriptRequested)
        self.script.showTakesRequested.connect(self.showLineTakesRequested)
        self.pages = QStackedWidget()
        for page in (self.clip, self.process, self.check):
            self.pages.addWidget(scrolling(page))
        self.pages.addWidget(scrolling(self.script, fill=True))
        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        self.pages.currentChanged.connect(self._fit_card)
        layout.addWidget(self.pages, 1)
        self.ready = ReadyCard(session)
        layout.addWidget(self.ready)
        self.modes.addWidget(review)

        recording = QWidget()
        rec_layout = vbox(recording, (16, 14, 16, 14), 12)
        rec_layout.addWidget(self._disabled_tabs())
        self.record_card = RecordCard(session)
        rec_layout.addWidget(self.record_card)
        rec_layout.addStretch(1)
        self.modes.addWidget(recording)

        idle = QWidget()
        idle_layout = vbox(idle, (28, 28, 28, 28), 10)
        idle_layout.addStretch(2)
        title = label('No clip open', size=15, weight=QFont.Weight.DemiBold)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_layout.addWidget(title)
        note = label('Open a take and its transcript, origin and allowed use are written here. Then process it, check the '
                     'measurements and keep it as a clip.', 'muted', wrap=True)
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_layout.addWidget(note)
        idle_layout.addStretch(3)
        self.modes.addWidget(idle)

        self.clip.suggestRequested.connect(self.suggestRequested)
        self.clip.copyRequested.connect(self.copyRequested)
        self.check.autoAnalyzeRequested.connect(self.autoAnalyzeRequested)
        self.check.autoFixRequested.connect(self.autoFixRequested)
        for signal, forward in ((self.ready.keepRequested, self.keepRequested),
                                (self.ready.rerecordRequested, self.rerecordRequested),
                                (self.ready.discardRequested, self.discardRequested),
                                (self.ready.folderRequested, self.folderRequested),
                                (self.ready.confirmRequested, self.confirmRequested)):
            signal.connect(forward)

    def _disabled_tabs(self):
        tabs = Segmented(self.TABS)
        tabs.setEnabled(False)
        return tabs

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_card()

    def _fit_card(self):
        script = self.pages.currentIndex() == self.SCRIPT_TAB
        self.ready.set_short(self.height() < (SHORT_HEIGHT_SCRIPT if script else SHORT_HEIGHT))

    def set_mode(self, mode):
        """REVIEW while a take is open, RECORDING while one is being made, IDLE when there is nothing to show."""
        if mode == self.RECORDING and self._mode != self.RECORDING:
            self.record_card.refresh()
        self._mode = mode
        self.modes.setCurrentIndex(mode)
        if mode == self.REVIEW:
            lay_out_now(self.ready)                 # its lines changed while it was hidden, as a take is recorded

    def show_tab(self, index):
        self.tabs.set_current(index)
        self.pages.setCurrentIndex(index)

    def focus_label(self):
        """Show the Clip tab with the cursor in the Label field, ready to give the take a name."""
        self.show_tab(self.CLIP_TAB)
        self.clip.name_edit.setFocus()
        self.clip.name_edit.selectAll()

    def refresh_meta(self, derived):
        self.clip.refresh()
        self.ready.refresh(derived)

    def refresh_edits(self):
        self.process.refresh()
        self.clip.refresh()
        self.refresh_advice()

    def refresh_analysis(self, derived):
        self.check.refresh(derived)
        self.ready.refresh(derived)

    def refresh_advice(self):
        self.check.auto.refresh()

    def refresh_script(self):
        self.script.refresh()
