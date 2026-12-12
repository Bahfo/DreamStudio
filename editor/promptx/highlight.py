from editor import *

from editor.promptx.engine import CommandLine


class PromptXHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self._build_rules()

    def _build_rules(self):
        self._error_fmt = QTextCharFormat()
        self._error_fmt.setForeground(QColor("#FF5252"))
        self._error_fmt.setFontWeight(QFont.Weight.Bold)

        self._cmd_fmt = QTextCharFormat()
        self._cmd_fmt.setForeground(QColor("#FFD740"))
        self._cmd_fmt.setFontWeight(QFont.Weight.Bold)

        self._num_fmt = QTextCharFormat()
        self._num_fmt.setForeground(QColor("#69F0AE"))

        self._success_fmt = QTextCharFormat()
        self._success_fmt.setForeground(QColor("#40C4FF"))
        self._success_fmt.setFontWeight(QFont.Weight.Bold)

        self._prompt_fmt = QTextCharFormat()
        self._prompt_fmt.setForeground(QColor("#888888"))

        # NOTE: the prompt is "<directory>$ "; group 1 is the prompt, group 2 the typed command name.
        self._prompt_rx = QRegularExpression(r"^(.*?\$ )(\S*)")

        self._num_rx = QRegularExpression(r"(?<![\d.:])\b\d+\b(?![\d.:])")

    def highlightBlock(self, text):
        if text.startswith("Error"):
            self.setFormat(0, len(text), self._error_fmt)
            return

        it = self._num_rx.globalMatch(text)
        while it.hasNext():
            match = it.next()
            self.setFormat(match.capturedStart(), match.capturedLength(), self._num_fmt)

        match = self._prompt_rx.match(text)
        if match.hasMatch():
            self.setFormat(0, match.capturedLength(1), self._prompt_fmt)
            if match.captured(2).lower() in CommandLine.COMMANDS:
                self.setFormat(match.capturedStart(2), match.capturedLength(2), self._cmd_fmt)
