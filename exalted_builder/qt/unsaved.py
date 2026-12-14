"""Guard operations which replace an edited character or party."""

from collections.abc import Callable

from PySide6.QtWidgets import QMessageBox, QWidget


def confirm_replace(parent: QWidget, label: str, save: Callable[[], bool]) -> bool:
    """Only discard after an explicit choice or a completed save."""
    button = QMessageBox.StandardButton
    choice = QMessageBox.question(parent, "Unsaved changes",
                                  f"Save changes to {label}?",
                                  button.Save | button.Discard | button.Cancel,
                                  button.Cancel)
    return choice == button.Discard or (choice == button.Save and save())
