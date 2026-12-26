"""The Qt theme (exalted_builder/qt/theme.py) — the rules a stylesheet must carry.

⚠ **A QSS rule is invisible to each other test in the suite.** Without a
`QPushButton:disabled` rule a disabled "Add" looks clickable. Without the `QCheckBox`
rule a read-only lock looks live.

These tests compare the pixels of an enabled control with a disabled one. A rule that
does not apply (wrong selector, overridden) fails here.

⚠ Checked-disabled must differ from unchecked-disabled too. Styling
`QCheckBox::indicator:disabled` alone replaces the tick with nothing, and a locked rule
that is ON would then render exactly like one that is OFF.
"""

import pytest

# ⚠ PySide6 is the OPTIONAL `qt` extra (pyproject), so it is legitimately absent on a
# machine that only runs the webapp. Skip the module rather than letting a bare import
# turn into a COLLECTION ERROR — that kills the whole run, not just these tests.
pytest.importorskip("PySide6", reason="the optional [qt] extra is not installed")

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QCheckBox, QMainWindow, QPushButton, QVBoxLayout, QWidget

from exalted_builder.editor_context import EditorContext
from exalted_builder.qt import theme as qtheme
from exalted_builder.ui import theme

# The checkbox INDICATOR only — the little box, not its caption.
#
# ⚠ Do not compare whole checkboxes. Qt dims the disabled TEXT itself, thus the images
# differ whether or not the indicator rule applies. Crop to the indicator.
_INDICATOR = QRect(0, 0, 18, 18)


def _render(qtbot, make, crop=None):
    """Render one control inside a themed host and return its pixels."""
    host = QWidget()
    lay = QVBoxLayout(host)
    widget = make()
    lay.addWidget(widget)
    qtheme.apply(host, theme.palette("Solar"))
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)
    image = widget.grab().toImage()
    return image if crop is None else image.copy(crop)


def _brightness(image) -> float:
    """Mean channel value over an image, 0 (black) to 255 (white)."""
    total = 0
    for y in range(image.height()):
        for x in range(image.width()):
            colour = image.pixelColor(x, y)
            total += colour.red() + colour.green() + colour.blue()
    return total / (image.width() * image.height() * 3)


def _button(enabled):
    def make():
        b = QPushButton("Add")
        b.setEnabled(enabled)
        return b
    return make


def _check(enabled, checked):
    def make():
        b = QCheckBox("Switched on")
        b.setChecked(checked)
        b.setEnabled(enabled)
        return b
    return make


def test_a_disabled_button_does_not_look_live(qtbot):
    """The original defect: the QSS gives every QPushButton the card shade, and a
    stylesheet beats the palette Qt would otherwise have greyed."""
    live = _render(qtbot, _button(True))
    dead = _render(qtbot, _button(False))
    assert live != dead


def test_a_disabled_checkbox_indicator_does_not_look_live(qtbot):
    """The same defect one widget class over — the state the ST Options lock relies on.

    ⚠ Compares BRIGHTNESS, not pixel equality. Qt's own drawing of the two states is not
    byte-identical (antialiasing on the border), so `!=` passed against the very defect
    this is named for; the measured gap was 7 out of 255, and INVERTED for a ticked box
    — the disabled one came out brighter. A player reads "live" off the bright fill, so
    that is what the assertion measures."""
    for checked in (False, True):
        live = _brightness(_render(qtbot, _check(True, checked), _INDICATOR))
        dead = _brightness(_render(qtbot, _check(False, checked), _INDICATOR))
        assert dead < live - 20, f"checked={checked}: live {live}, disabled {dead}"


def test_a_disabled_checkbox_still_shows_whether_it_is_on(qtbot):
    """⚠ The negative control for the fix above. Greying the indicator by replacing its
    drawing loses the tick, and a locked rule that is ON reads as OFF."""
    off = _brightness(_render(qtbot, _check(False, False), _INDICATOR))
    on = _brightness(_render(qtbot, _check(False, True), _INDICATOR))
    assert abs(on - off) > 20, f"off {off}, on {on}"


# --------------------------------------------------------------------------- #
# The two DOCUMENT surfaces — the Sheet tab and the party window's Reference tab
# --------------------------------------------------------------------------- #

def _document_pages(ruleset):
    """The port's two read-only document surfaces, built for one character each."""
    from exalted_builder.models.character import Character
    from exalted_builder.qt.party import ReferencePage
    from exalted_builder.qt.sheet import SheetPage
    char = Character(id="c", name="Tirnis", exalt_type="Dragon-Blooded")
    return [SheetPage(ruleset, EditorContext(char)), ReferencePage(ruleset)]


def test_no_document_surface_is_a_white_page_on_the_dark_app(qtbot, ruleset):
    """The Sheet and Reference tabs shipped as light "paper" while every other surface
    was dark, which reads as a flashbang between tabs (human's ruling).

    ⚠ Measures the RENDERED page, not the stylesheet string: the shell QSS hands every
    QTextBrowser the card shade, so a document that sets only its own text colours looks
    right in the HTML and wrong on screen."""
    for page in _document_pages(ruleset):
        qtbot.addWidget(page)
        page.resize(600, 600)
        page.show()
        qtbot.waitExposed(page)
        shade = _brightness(page.view.grab().toImage())
        assert shade < 120, f"{type(page).__name__} renders at {shade}/255"


@pytest.fixture
def light_system(qapp):
    """A light SYSTEM palette. On a dark desktop an absent text colour does not show."""
    before = qapp.palette()
    light = QPalette(QColor("#efefef"))
    light.setColor(QPalette.WindowText, QColor("#000000"))
    qapp.setPalette(light)
    yield
    qapp.setPalette(before)


def _lightest(image) -> int:
    return max(image.pixelColor(x, y).lightness()
               for x in range(image.width()) for y in range(image.height()))


def test_an_enabled_checkbox_caption_is_light_under_a_light_system_palette(
        qtbot, light_system):
    """The caption took the text colour of the SYSTEM palette: black on the dark page.

    ⚠ Grab the HOST, not the checkbox. A grab of the checkbox alone has a light backdrop,
    and the lightest pixel is then light with the fault also."""
    host = QWidget()
    box = QCheckBox("Switched on")
    QVBoxLayout(host).addWidget(box)
    qtheme.apply(host, theme.palette("Solar"))
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)
    area = box.geometry().adjusted(_INDICATOR.width() + 4, 0, 0, 0)
    assert _lightest(host.grab().toImage().copy(area)) > 180


def test_the_status_message_is_light_under_a_light_system_palette(qtbot, light_system):
    """"Saved to …" is the only sign of a save with no dialog."""
    win = QMainWindow()
    qtheme.apply(win, theme.palette("Solar"))
    qtbot.addWidget(win)
    win.resize(400, 200)
    bar = win.statusBar()
    bar.setSizeGripEnabled(False)
    bar.showMessage("Saved to hero.json")
    win.show()
    qtbot.waitExposed(win)
    assert _lightest(win.grab().toImage().copy(bar.geometry().adjusted(2, 4, -2, -2))) > 180
