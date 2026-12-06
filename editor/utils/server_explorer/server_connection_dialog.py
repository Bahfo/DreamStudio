import re
import socket

import paramiko

from editor import *


class ConnectionWorker(QThread):
    finished = pyqtSignal(bool, str, object)

    def __init__(self, address, port, username, password):
        super().__init__()

        self.address = address
        self.port = port
        self.username = username
        self.password = password

    def run(self):
        client = paramiko.SSHClient()
        client.load_system_host_keys()
        client.set_missing_host_key_policy(paramiko.RejectPolicy())

        try:
            # Check TCP availability and establish SSH authentication.
            client.connect(
                hostname=self.address,
                port=self.port,
                username=self.username,
                password=self.password,
                timeout=5,
                banner_timeout=5,
                auth_timeout=5,
            )

            self.finished.emit(True, "Connected successfully", client)

        except paramiko.AuthenticationException:
            client.close()
            self.finished.emit(False, "Authentication failed", None)

        except paramiko.BadHostKeyException:
            client.close()
            self.finished.emit(False, "SSH host key verification failed", None)

        except paramiko.SSHException as exc:
            client.close()
            self.finished.emit(False, f"SSH error: {exc}", None)

        except (socket.timeout, TimeoutError):
            client.close()
            self.finished.emit(False, "Connection timed out", None)

        except OSError as exc:
            client.close()
            self.finished.emit(False, f"Network error: {exc}", None)

        except Exception as exc:
            client.close()
            self.finished.emit(False, f"Unexpected error: {exc}", None)


class ConnectionDialog(QWidget):
    def __init__(self, _parent=None):
        super().__init__(_parent)

        self.setContentsMargins(0, 0, 0, 0)

        self._layout = QVBoxLayout(self)

        self.is_ip_verified = False
        self.is_port_verified = False
        self.is_connected = False

        self.ssh_client = None
        self.connection_worker = None

        self._title_label = QLabel("Add New SSH Connection")
        self._title_label.setStyleSheet("background-color: transparent;")

        data = [
            "For a remote connection to succeed, the following should be satisfied:",
            "    1. The server is running an SSH server.",
            "    2. The server is reachable over the network.",
            "    3. The SSH port is available.",
            "    4. The server permits the requested authentication method.",
            "    5. The client provides valid credentials.",
            "    6. The server host identity is verified.",
        ]

        self._layout.addWidget(self._title_label)

        for item in data:
            self._layout.addWidget(QLabel(item))

        self._layout.addStretch(1)

        # IP address
        self.ip_line = QLineEdit()
        self.ip_line.setPlaceholderText("Enter server IP address")

        self.check_label = QLabel("")

        # Port
        self.port_line = QLineEdit()
        self.port_line.setPlaceholderText("Enter server port (usually 22)")

        self.check_port = QLabel("")

        # Username
        self.userName_line = QLineEdit()
        self.userName_line.setPlaceholderText("Enter username")

        # Password
        self.password_line = QLineEdit()
        self.password_line.setPlaceholderText("Enter password")
        self.password_line.setEchoMode(QLineEdit.EchoMode.Password)

        # Connection button
        self._conenct_btn = QPushButton("Test Connection")

        self._layout.addWidget(QLabel("Server IP Address"))
        self._layout.addWidget(self.ip_line)
        self._layout.addWidget(self.check_label)

        self._layout.addWidget(QLabel("Server Port"))
        self._layout.addWidget(self.port_line)
        self._layout.addWidget(self.check_port)

        self._layout.addWidget(QLabel("Username"))
        self._layout.addWidget(self.userName_line)

        self._layout.addWidget(QLabel("Password"))
        self._layout.addWidget(self.password_line)

        self._layout.addSpacing(10)
        self._layout.addWidget(self._conenct_btn)

        self._layout.addStretch(4)

        # Signals
        self.ip_line.textChanged.connect(self.checkIfIPCorrect)
        self.port_line.textChanged.connect(self.checkPort)
        self._conenct_btn.clicked.connect(self.testConnection)

    def checkIfIPCorrect(self):
        address = self.ip_line.text().strip()

        expression = re.compile(
            r"^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}"
            r"(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$"
        )

        if expression.fullmatch(address):
            self.check_label.setText("IP address is valid")
            self.check_label.setStyleSheet("color: #50CD37;")
            self.ip_line.setStyleSheet("border: 1px solid #50CD37;")
            self.is_ip_verified = True

        else:
            self.check_label.setText("Invalid IP address")
            self.check_label.setStyleSheet("color: #CD3737;")
            self.ip_line.setStyleSheet("border: 1px solid #CD3737;")
            self.is_ip_verified = False

        self.updateButtonState()

    def checkPort(self):
        try:
            port = int(self.port_line.text())
            if not 1 <= port <= 65535:
                raise ValueError

            self.check_port.setText("Valid port number")
            self.check_port.setStyleSheet("color: #50CD37;")
            self.port_line.setStyleSheet("border: 1px solid #50CD37;")
            self.is_port_verified = True

        except ValueError:
            self.check_port.setText("Invalid port number")
            self.check_port.setStyleSheet("color: #CD3737;")
            self.port_line.setStyleSheet("border: 1px solid #CD3737;")
            self.is_port_verified = False

        self.updateButtonState()

    def updateButtonState(self):
        if self.is_connected:
            return

        if self.is_ip_verified and self.is_port_verified:
            self._conenct_btn.setEnabled(True)
        else:
            self._conenct_btn.setEnabled(False)

    def testConnection(self):
        if not (self.is_ip_verified and self.is_port_verified):
            return

        if self.connection_worker and self.connection_worker.isRunning():
            return

        if self.is_connected:
            return

        self._conenct_btn.setEnabled(False)
        self._conenct_btn.setText("Connecting to SSH Server...")

        self.connection_worker = ConnectionWorker(
            self.ip_line.text().strip(),
            int(self.port_line.text()),
            self.userName_line.text().strip(),
            self.password_line.text(),
        )

        self.connection_worker.finished.connect(self.onConnectionFinished)
        self.connection_worker.start()

    def onConnectionFinished(self, success, message, client):
        self._conenct_btn.setEnabled(True)

        if success:
            self.ssh_client = client
            self.is_connected = True
            self._conenct_btn.setText("Connected")
            self._conenct_btn.setEnabled(False)

        else:
            self.ssh_client = None
            self.is_connected = False
            self._conenct_btn.setText("Retry")
        self.connection_worker = None

    def closeEvent(self, event):
        if self.ssh_client:
            self.ssh_client.close()
            self.ssh_client = None
        super().closeEvent(event)
