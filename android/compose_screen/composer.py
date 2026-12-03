from PyQt6.QtWidgets import *
from PyQt6.QtCore import *
from PyQt6.QtGui import *
from phone_screen import PhoneScreenWidget

import sys


class Composer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setContentsMargins(5, 5, 5, 5)
        self._layout = QVBoxLayout(self)

        self._screen = PhoneScreenWidget()
        self._editor = QPlainTextEdit()
        self._hotbar_elements = QHBoxLayout()
        self._hotbar_elements.setSpacing(10)

        self._main_layout = QHBoxLayout()
        self._main_layout.setSpacing(10)

        self.options_btn = self.create_icon_button(
            "assets/menus/squares.png",
            "Open Options",
        )

        self.hot_reload_btn = self.create_icon_button(
            "assets/menus/hot_run.png",
            "Reload",
        )

        self.select_device_btn = self.create_icon_button(
            "assets/menus/devices.png",
            "Select Preview Device",
        )

        self._hotbar_elements.setContentsMargins(2, 2, 2, 2)
        self._hotbar_elements.addWidget(self.options_btn)
        self._hotbar_elements.addWidget(self.hot_reload_btn)
        self._hotbar_elements.addWidget(self.select_device_btn)
        self._hotbar_elements.addStretch()

        self._layout.addLayout(self._hotbar_elements)
        self._layout.addSpacing(5)

        self._main_layout.addWidget(self._editor)
        self._main_layout.addWidget(self._screen)

        self._layout.addLayout(self._main_layout)

        self._layout.addStretch()

    def create_icon_button(
        self,
        icon_path: str,
        tooltip: str,
        icon_size: QSize = QSize(18, 18),
        button_size: QSize = QSize(22, 22),
    ) -> QPushButton:
        button = QPushButton("")
        button.setIcon(QIcon(icon_path))
        button.setIconSize(icon_size)
        button.setFixedSize(button_size)
        button.setToolTip(tooltip)

        return button


def main():
    app = QApplication(sys.argv)

    window = Composer()
    window.setWindowTitle("DreamStudio - Android Composer")
    window.resize(400, 720)

    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
