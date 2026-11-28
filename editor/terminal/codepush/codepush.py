from editor import *


class CodePushWindow(QWidget):
    """
    Main Widget for CodePush utility connection
    """

    def __init__(self, parent):
        super().__init__(parent)

        self._layout = QVBoxLayout(self)
        self.header = QHBoxLayout(self._layout)

        self.titlebar = QLabel("CodePush")
