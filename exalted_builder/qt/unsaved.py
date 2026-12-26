"""Guard operations which replace an edited character or party, and complete an open edit."""

from collections.abc import Callable

from PySide6.QtWidgets import QMessageBox, QWidget
from shiboken6 import isValid


def commit_pending(window: QWidget) -> None:
    """Write the text of the focused field to the document.

    Some fields write on `editingFinished` only, and that signal needs a focus change.
    ⚠ A shortcut and a toolbar button do not move the focus. Without this call, a save
    writes the OLD value, and the dirty check reports no change. A file dialog hides this
    fault, because it takes the focus.

    The signal can rebuild the page. Thus give the focus back only to a live widget."""
    field = window.focusWidget()
    if field is None or not field.hasFocus():
        return
    field.clearFocus()
    if isValid(field) and field.isVisible():
        field.setFocus()


def confirm_replace(parent: QWidget, label: str, save: Callable[[], bool]) -> bool:
    """Only discard after an explicit choice or a completed save."""
    button = QMessageBox.StandardButton
    choice = QMessageBox.question(parent, "Unsaved changes",
                                  f"Save changes to {label}?",
                                  button.Save | button.Discard | button.Cancel,
                                  button.Cancel)
    return choice == button.Discard or (choice == button.Save and save())
