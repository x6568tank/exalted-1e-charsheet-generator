"""exalted_builder/qt/window_state.py — the size and the position of a window.

Input: a window, a QSettings and a key. Output: the window has the geometry of its last
close. Mechanism: `saveGeometry` and `restoreGeometry` of Qt, which also hold the maximized
state and move a window that is off the screen.

⚠ `settings` is None in the tests and in the smoke test. The window then keeps its default
size, and nothing is written. Do not make a QSettings inside a window class: each test then
writes to the settings of the user.

⚠ Wayland does not let a program read or set its window position. There, only the size and
the maximized state return.
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSettings
from PySide6.QtWidgets import QWidget

from exalted_builder import branding


def user_settings() -> QSettings:
    """The settings file of this user. ⚠ Use the INI format. The native format on Windows is
    the registry, and the user cannot delete a bad file there."""
    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope,
                     branding.ORG_NAME, branding.APP_NAME)


def restore(window: QWidget, settings: QSettings | None, key: str) -> None:
    """Give `window` its stored geometry. An absent or damaged value changes nothing."""
    if settings is None:
        return
    stored = settings.value(key)
    if isinstance(stored, QByteArray):
        window.restoreGeometry(stored)


def remember(window: QWidget, settings: QSettings | None, key: str) -> None:
    """Store the geometry of `window`. ⚠ `sync` writes the file now. The process can end
    before Qt writes it."""
    if settings is None:
        return
    settings.setValue(key, window.saveGeometry())
    settings.sync()
