import sys
from pathlib import Path

from PyQt6.QtWidgets import *
from PyQt6.QtCore import *
from PyQt6.QtGui import *


class IDEStartPage(QWidget):
    def __init__(self, _parent=None):
        super().__init__(_parent)

        self.setWindowTitle("DreamStudio IDE")
        self.resize(1024, 750)

        self.assets_dir = Path("assets")
        self.whats_new_file = self.assets_dir / "whats_new.md"

        self._setup_ui()
        self._load_whats_new()

    def _setup_ui(self):
        self.setContentsMargins(0, 0, 0, 0)

        self.setStyleSheet("""
          QLabel {background-color: transparent;}
          QTextBrowser {
              background-color: #252526;
              color: #cccccc;
              border: 1px solid #353535;
              border-radius: 4px;
              padding: 12px;
              font-size: 13px;
              selection-background-color: #264f78;
          }
        """)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(32, 28, 32, 28)
        self._layout.setSpacing(0)

        self._create_header()
        self._layout.addSpacing(24)
        self._add_separator()

        self._create_quick_actions()

        self._layout.addSpacing(24)
        self._add_separator()

        self._create_whats_new()
        self._layout.addStretch()

    def _create_header(self):
        self._welcome_layout = QHBoxLayout()
        self._welcome_layout.setSpacing(12)

        self._welcome_icon = QLabel()
        pixmap = QPixmap(str(self.assets_dir / "ds_gray.png"))
        if not pixmap.isNull():
            self._welcome_icon.setPixmap(
                pixmap.scaled(
                    36,
                    36,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

        self.welcome_label = QLabel("DreamStudio IDE")
        self.welcome_label.setStyleSheet("font-size: 26px;")

        self._welcome_layout.addWidget(self._welcome_icon)
        self._welcome_layout.addWidget(self.welcome_label)
        self._welcome_layout.addStretch()

        self._layout.addLayout(self._welcome_layout)

        self._subtitle = QLabel("Editing Enhanced Experience")
        self._subtitle.setStyleSheet("""
          font-size: 15px;
          margin-left: 48px;
        """)

        self._layout.addWidget(self._subtitle)

    def _add_separator(self):
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFixedHeight(1)
        separator.setStyleSheet("border: none;")
        self._layout.addWidget(separator)

    def _create_quick_actions(self):
        section_layout = QVBoxLayout()
        title = QLabel("Quick Actions")
        title.setStyleSheet("font-size: 18px;")

        section_layout.addWidget(title)
        section_layout.addSpacing(10)

        buttons_layout = QHBoxLayout()
        self.new_project_button = QPushButton("New Project")
        self.new_project_button.setFixedSize(150, 28)

        self.open_recent_button = QPushButton("Open Recent Project")
        self.open_recent_button.setFixedSize(150, 28)

        self.new_project_button.clicked.connect(self._new_project)
        self.open_recent_button.clicked.connect(self._open_recent_project)

        buttons_layout.addWidget(self.new_project_button)
        buttons_layout.addSpacing(10)
        buttons_layout.addWidget(self.open_recent_button)

        section_layout.addLayout(buttons_layout)
        buttons_layout.addStretch()

        self._layout.addSpacing(10)
        self._layout.addLayout(section_layout)
        self._layout.addSpacing(10)

    def _create_whats_new(self):
        section_layout = QVBoxLayout()
        section_layout.setSpacing(12)

        self.whats_new_browser = QTextBrowser()
        self.whats_new_browser.setOpenExternalLinks(True)
        self.whats_new_browser.setOpenLinks(True)
        self.whats_new_browser.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.whats_new_browser.setStyleSheet("""
          border: none;
          font-weight: normal;
          background-color: transparent;
        """)

        section_layout.addWidget(self.whats_new_browser)

        self._layout.addSpacing(20)
        self._layout.addLayout(section_layout, 1)

        self.whats_new_browser.document().setDefaultStyleSheet("""
          body {font-family: Arial; font-size: 10pt;}
          h1 {font-size: 18pt; font-weight: normal;}
          h2 {font-size: 16pt; font-weight: normal;}
          h3 {font-size: 12pt; font-weight: normal;}
          code, pre {font-family: monospace;}
        """)

    def _load_whats_new(self):
        if not self.whats_new_file.exists():
            markdown = "No release notes are currently available."
        else:
            markdown = self.whats_new_file.read_text(encoding="utf-8")
            self.whats_new_browser.document().setBaseUrl(
                QUrl.fromLocalFile(str(self.whats_new_file.resolve().parent) + "/")
            )

        self.whats_new_browser.setMarkdown(markdown)
        self._normalize_markdown_fonts()

    def _normalize_markdown_fonts(self):
        document = self.whats_new_browser.document()

        heading_sizes = {
            1: 18,
            2: 16,
            3: 12,
        }

        block = document.begin()

        while block.isValid():
            cursor = QTextCursor(block)

            block_format = block.blockFormat()
            heading_level = block_format.headingLevel()

            # Normalize paragraph spacing.
            block_format.setTopMargin(6)
            block_format.setBottomMargin(6)
            block_format.setLineHeight(
                125,
                QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
            )

            if heading_level in heading_sizes:
                block_format.setTopMargin(14)
                block_format.setBottomMargin(6)
                cursor.setBlockFormat(block_format)

                cursor.select(QTextCursor.SelectionType.BlockUnderCursor)

                char_format = QTextCharFormat()
                char_format.setFont(
                    QFont(
                        "Arial",
                        heading_sizes[heading_level],
                        QFont.Weight.Normal,
                    )
                )
                char_format.setFontWeight(QFont.Weight.Normal)

                cursor.setCharFormat(char_format)
            else:
                cursor.setBlockFormat(block_format)

            block = block.next()

    def _new_project(self):
        print("New Project clicked")

    def _open_recent_project(self):
        print("Open Recent Project clicked")


if __name__ == "__main__":
    app = QApplication(sys.argv)

    window = IDEStartPage()
    window.show()

    sys.exit(app.exec())
