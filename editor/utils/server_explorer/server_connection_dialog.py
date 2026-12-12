from editor import *
import paramiko
import ipaddress

_known_hosts_lock = threading.Lock()


@dataclass(frozen=True)
class SSHConnectionCredentials:
    host: str
    port: int
    username: str
    auth_method: str
    password: str | None = field(default=None, repr=False)
    key_filename: str | None = None
    key_passphrase: str | None = field(default=None, repr=False)


class ConnectionWorker(QThread):
    status_changed = pyqtSignal(str)

    def __init__(self, credentials, mode="connect", parent=None):
        super().__init__(parent)

        self.credentials = credentials
        self.mode = mode

        self.success = False
        self.message = "Connection failed."
        self.client = None
        self.is_new_host = False

    @staticmethod
    def getKnownHostsPath():
        return Path.home() / ".ssh" / "known_hosts"

    @staticmethod
    def getHostKeyName(host, port):
        if port == 22:
            return host

        return f"[{host}]:{port}"

    @staticmethod
    def saveHostKey(host, port, key):
        path = ConnectionWorker.getKnownHostsPath()
        host_key_name = ConnectionWorker.getHostKeyName(host, port)

        with _known_hosts_lock:
            host_keys = paramiko.HostKeys()

            if path.is_file():
                host_keys.load(str(path))

            entries = host_keys.lookup(host_key_name)

            if entries is not None:
                existing_key = entries.get(key.get_name())

                if existing_key is None or existing_key.asbytes() != key.asbytes():
                    raise paramiko.SSHException(
                        "The server host key does not match the trusted key."
                    )

                return False

            host_keys.add(
                host_key_name,
                key.get_name(),
                key,
            )

            path.parent.mkdir(
                parents=True,
                exist_ok=True,
                mode=0o700,
            )

            descriptor, temporary_path = tempfile.mkstemp(
                prefix=".known_hosts.",
                dir=str(path.parent),
            )

            os.close(descriptor)

            try:
                host_keys.save(temporary_path)
                os.chmod(temporary_path, 0o600)
                os.replace(temporary_path, str(path))

            finally:
                if os.path.exists(temporary_path):
                    os.unlink(temporary_path)

        return True

    @staticmethod
    def loadPrivateKey(filename, passphrase=None):
        key_classes = [
            getattr(paramiko, "Ed25519Key", None),
            getattr(paramiko, "ECDSAKey", None),
            getattr(paramiko, "RSAKey", None),
            getattr(paramiko, "DSSKey", None),
        ]

        errors = []

        for key_class in key_classes:
            if key_class is None:
                continue

            try:
                return key_class.from_private_key_file(
                    filename,
                    password=passphrase or None,
                )

            except paramiko.PasswordRequiredException:
                raise

            except (paramiko.SSHException, ValueError, OSError) as exc:
                errors.append(str(exc))

        details = errors[-1] if errors else "Unsupported private key format."

        raise paramiko.SSHException(f"Unable to load private key: {details}")

    def verifyHost(self):
        sock = None
        transport = None

        try:
            self.status_changed.emit("Testing Connection and Verifying")

            sock = socket.create_connection(
                (
                    self.credentials.host,
                    self.credentials.port,
                ),
                timeout=5,
            )

            transport = paramiko.Transport(sock)
            transport.banner_timeout = 5
            transport.start_client(timeout=5)

            remote_key = transport.get_remote_server_key()

            self.is_new_host = self.saveHostKey(
                self.credentials.host,
                self.credentials.port,
                remote_key,
            )

            self.success = True

            if self.is_new_host:
                self.message = "Host key verified and added to known_hosts."
            else:
                self.message = "Host key is already trusted."

        except (socket.timeout, TimeoutError):
            self.message = "Connection timed out."

        except OSError as exc:
            self.message = f"Network error: {exc}"

        except paramiko.SSHException as exc:
            self.message = f"SSH verification error: {exc}"

        except Exception as exc:
            self.message = f"Unexpected verification error: {exc}"

        finally:
            if transport is not None:
                transport.close()
            elif sock is not None:
                sock.close()

    def connectToServer(self):
        credentials = self.credentials
        client = paramiko.SSHClient()

        try:
            client.load_system_host_keys()
            client.set_missing_host_key_policy(paramiko.RejectPolicy())

            connection_arguments = {
                "hostname": credentials.host,
                "port": credentials.port,
                "username": credentials.username,
                "timeout": 5,
                "banner_timeout": 5,
                "auth_timeout": 5,
                "allow_agent": False,
                "look_for_keys": False,
            }

            if credentials.auth_method == "password":
                connection_arguments["password"] = credentials.password

            elif credentials.auth_method == "private_key":
                connection_arguments["pkey"] = self.loadPrivateKey(
                    credentials.key_filename,
                    credentials.key_passphrase,
                )

            else:
                raise ValueError("Unsupported authentication method.")

            client.connect(**connection_arguments)

            transport = client.get_transport()

            if transport is None or not transport.is_active():
                raise paramiko.SSHException("SSH transport was not established.")

            self.success = True
            self.message = "SSH connection established successfully."
            self.client = client

        except paramiko.BadHostKeyException:
            self.message = "SSH host key verification failed."

        except paramiko.PasswordRequiredException:
            self.message = "The SSH private key requires a passphrase."

        except paramiko.AuthenticationException:
            self.message = "Authentication failed. Check your credentials."

        except (socket.timeout, TimeoutError):
            self.message = "Connection timed out."

        except OSError as exc:
            self.message = f"Network error: {exc}"

        except paramiko.SSHException as exc:
            self.message = f"SSH error: {exc}"

        except Exception as exc:
            self.message = f"Unexpected error: {exc}"

        finally:
            if not self.success:
                client.close()

    def run(self):
        if self.mode == "verify":
            self.verifyHost()
        else:
            self.connectToServer()


class ConnectionDialog(QWidget):

    connection_established = pyqtSignal(object, object)
    connection_failed = pyqtSignal(str)

    _ipv4_pattern = re.compile(
        r"^(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
        r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$"
    )

    _dns_pattern = re.compile(
        r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)"
        r"(?:\.(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?))*$"
    )

    def __init__(self, _parent=None):
        super().__init__(_parent)

        self.setContentsMargins(0, 0, 0, 0)

        self.is_address_verified = False
        self.is_port_verified = False
        self.is_connected = False

        self.ssh_client = None
        self.connection_worker = None

        self.connection_credentials = None
        self._pending_credentials = None

        self._verified_target = None
        self._button_target = None

        self._close_when_worker_finishes = False
        self.connection_logs = []

        self._layout = QVBoxLayout(self)

        self._title_label = QLabel("Add New SSH Connection")
        self._title_label.setStyleSheet("background-color: transparent;")

        self._layout.addWidget(self._title_label)

        information = [
            "Add a new SSH Connection or Connect to a Known Server.",
            "Server Explorer allows you to connect to servers and work remotely.",
            "Enter the server address and connection credentials below.",
        ]

        for item in information:
            self._layout.addWidget(QLabel(item))

        self._layout.addStretch(1)

        self.address_line = QLineEdit()
        self.address_line.setPlaceholderText("Enter server IP address or domain name")

        self.check_label = QLabel("")

        self._layout.addWidget(QLabel("Server Address"))
        self._layout.addWidget(self.address_line)
        self._layout.addWidget(self.check_label)

        self.port_line = QLineEdit()
        self.port_line.setPlaceholderText("SSH port (default: 22)")
        self.port_line.setText("22")

        self.check_port = QLabel("")

        self._layout.addWidget(QLabel("Server Port"))
        self._layout.addWidget(self.port_line)
        self._layout.addWidget(self.check_port)

        self.username_line = QLineEdit()
        self.username_line.setPlaceholderText("Enter SSH username")

        self._layout.addWidget(QLabel("Username"))
        self._layout.addWidget(self.username_line)

        self._layout.addSpacing(16)

        self._auth_method_label = QLabel("Authentication Method")
        self._auth_method_label.setStyleSheet("""
            font-size: 14px;
            font-weight: 600;
            background-color: transparent;
        """)

        self.auth_method_combo = QComboBox()

        self.auth_method_combo.addItem(
            "Password Authentication",
            "password",
        )

        self.auth_method_combo.addItem(
            "SSH Private Key Authentication",
            "private_key",
        )

        self.auth_method_combo.setMinimumHeight(32)

        self.auth_method_combo.setStyleSheet("""
            QComboBox {
                padding: 5px 28px 5px 8px;
            }

            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 26px;
                border-left: 1px solid #444444;
            }

            QComboBox::down-arrow {
                image: none;
                width: 0px;
                height: 0px;
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 6px solid #AAAAAA;
            }
        """)

        self._layout.addWidget(self._auth_method_label)
        self._layout.addSpacing(5)
        self._layout.addWidget(self.auth_method_combo)

        self._password_label = QLabel("Password")

        self.password_line = QLineEdit()
        self.password_line.setPlaceholderText("Enter SSH password")
        self.password_line.setEchoMode(QLineEdit.EchoMode.Password)

        self._layout.addWidget(self._password_label)
        self._layout.addWidget(self.password_line)

        self._key_file_label = QLabel("SSH Private Key")

        self.key_file_line = QLineEdit()
        self.key_file_line.setPlaceholderText("Select an SSH private key")

        self._browse_key_btn = QPushButton("Browse")

        self._key_file_layout = QHBoxLayout()
        self._key_file_layout.addWidget(self.key_file_line)
        self._key_file_layout.addWidget(self._browse_key_btn)

        self._layout.addWidget(self._key_file_label)
        self._layout.addLayout(self._key_file_layout)

        self._key_passphrase_label = QLabel("Private Key Passphrase (Optional)")

        self.key_passphrase_line = QLineEdit()
        self.key_passphrase_line.setPlaceholderText("Enter private key passphrase")
        self.key_passphrase_line.setEchoMode(QLineEdit.EchoMode.Password)

        self._layout.addWidget(self._key_passphrase_label)
        self._layout.addWidget(self.key_passphrase_line)

        self.connection_status_label = QLabel("Not connected")

        self._layout.addWidget(self.connection_status_label)

        self._layout.addSpacing(10)

        self.status_btns_layout = QHBoxLayout()
        self.status_btns_layout.addStretch()

        self._connect_btn = QPushButton("Connect to Server")
        self._connect_btn.setStyleSheet("""
            background-color: transparent;
            border: 1px solid #1D66AF;
            color: #1D66AF;
        """)

        self._log_btn = QPushButton("Show Logs")
        self._log_btn.setStyleSheet("""
            background-color: transparent;
            border: 1px solid #7143CF;
            color: #7143CF;
        """)

        self.status_btns_layout.addWidget(self._connect_btn)
        self.status_btns_layout.addWidget(self._log_btn)

        self._layout.addLayout(self.status_btns_layout)

        self._log_btn.hide()

        self._layout.addStretch(1)

        self._form_widgets = [
            self.address_line,
            self.port_line,
            self.username_line,
            self.auth_method_combo,
            self.password_line,
            self.key_file_line,
            self._browse_key_btn,
            self.key_passphrase_line,
        ]

        self.address_line.textChanged.connect(self.checkAddress)

        self.port_line.textChanged.connect(self.checkPort)

        self.username_line.textChanged.connect(self.updateButtonState)

        self.password_line.textChanged.connect(self.updateButtonState)

        self.key_file_line.textChanged.connect(self.updateButtonState)

        self.auth_method_combo.currentIndexChanged.connect(
            self.updateAuthenticationFields
        )

        self._browse_key_btn.clicked.connect(self.browsePrivateKey)

        self._connect_btn.clicked.connect(self.testConnection)

        self._log_btn.clicked.connect(self.showLogs)

        self.updateAuthenticationFields()
        self.checkAddress()
        self.checkPort()

    @classmethod
    def validateAddress(cls, address):
        address = address.strip()

        if address.startswith("[") and address.endswith("]"):
            address = address[1:-1]

        if not address:
            raise ValueError("Server address is required.")

        if cls._ipv4_pattern.fullmatch(address):
            return address, "IP address"

        try:
            ipaddress.IPv6Address(address)
            return address, "IP address"

        except ValueError:
            pass

        if re.fullmatch(r"[0-9.]+", address):
            raise ValueError("Invalid IP address.")

        try:
            hostname = address.rstrip(".").encode("idna").decode("ascii")

        except UnicodeError as exc:
            raise ValueError("Invalid domain name.") from exc

        if len(hostname) > 253 or not cls._dns_pattern.fullmatch(hostname):
            raise ValueError("Invalid IP address or domain name.")

        return hostname.lower(), "domain name"

    def getCurrentTarget(self):
        host, _ = self.validateAddress(self.address_line.text())

        port_text = self.port_line.text().strip()
        port = int(port_text) if port_text else 22

        if not 1 <= port <= 65535:
            raise ValueError("Invalid port number.")

        return host, port

    def isHostKnown(self, host, port):
        path = ConnectionWorker.getKnownHostsPath()

        if not path.is_file():
            return False

        host_key_name = ConnectionWorker.getHostKeyName(
            host,
            port,
        )

        with _known_hosts_lock:
            host_keys = paramiko.HostKeys()
            host_keys.load(str(path))

            return host_keys.lookup(host_key_name) is not None

    def checkAddress(self, _text=None):
        address = self.address_line.text().strip()

        if not address:
            self.check_label.setText("")
            self.check_label.setStyleSheet("")
            self.address_line.setStyleSheet("")

            self.is_address_verified = False

            self.updateButtonState()
            return

        try:
            _, address_type = self.validateAddress(address)

            self.check_label.setText(f"Valid {address_type}")
            self.check_label.setStyleSheet("color: #50CD37;")
            self.address_line.setStyleSheet("border: 1px solid #50CD37;")

            self.is_address_verified = True

        except ValueError as exc:
            self.check_label.setText(str(exc))
            self.check_label.setStyleSheet("color: #CD3737;")
            self.address_line.setStyleSheet("border: 1px solid #CD3737;")

            self.is_address_verified = False

        self.updateButtonState()

    def checkPort(self, _text=None):
        port_text = self.port_line.text().strip()

        try:
            port = int(port_text) if port_text else 22

            if not 1 <= port <= 65535:
                raise ValueError

            self.check_port.setText(f"Valid port number ({port})")
            self.check_port.setStyleSheet("color: #50CD37;")
            self.port_line.setStyleSheet("border: 1px solid #50CD37;")

            self.is_port_verified = True

        except ValueError:
            self.check_port.setText("Invalid port number")
            self.check_port.setStyleSheet("color: #CD3737;")
            self.port_line.setStyleSheet("border: 1px solid #CD3737;")

            self.is_port_verified = False

        self.updateButtonState()

    def updateAuthenticationFields(self, _index=None):
        auth_method = self.auth_method_combo.currentData()

        password_mode = auth_method == "password"
        key_mode = auth_method == "private_key"

        self._password_label.setVisible(password_mode)
        self.password_line.setVisible(password_mode)

        self._key_file_label.setVisible(key_mode)
        self.key_file_line.setVisible(key_mode)
        self._browse_key_btn.setVisible(key_mode)

        self._key_passphrase_label.setVisible(key_mode)
        self.key_passphrase_line.setVisible(key_mode)

        self.updateButtonState()

    def browsePrivateKey(self):
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Select SSH Private Key",
            str(Path.home() / ".ssh"),
            "SSH Private Keys (*id_rsa *id_ed25519 *id_ecdsa *.pem *.key);;All Files (*)",
        )

        if filename:
            self.key_file_line.setText(filename)

    def setFormEnabled(self, enabled):
        for widget in self._form_widgets:
            widget.setEnabled(enabled)

    def updateButtonState(self, *_args):
        if self.is_connected:
            self._connect_btn.setEnabled(False)
            return

        if self.connection_worker is not None:
            self._connect_btn.setEnabled(False)
            return

        target = None

        if self.is_address_verified and self.is_port_verified:
            try:
                target = self.getCurrentTarget()
            except ValueError:
                pass

        if target != self._button_target:
            self._button_target = target
            self._verified_target = None

            self._connect_btn.setText("Connect to Server")

        if target is not None and target == self._verified_target:
            self._connect_btn.setText("Connect")

        auth_method = self.auth_method_combo.currentData()

        username_valid = bool(self.username_line.text().strip())

        if auth_method == "password":
            authentication_valid = bool(self.password_line.text())

        elif auth_method == "private_key":
            key_path = Path(self.key_file_line.text().strip()).expanduser()

            authentication_valid = key_path.is_file()

        else:
            authentication_valid = False

        self._connect_btn.setEnabled(
            self.is_address_verified
            and self.is_port_verified
            and username_valid
            and authentication_valid
        )

    def addConnectionLog(self, message):
        timestamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")

        self.connection_logs.append(f"[{timestamp}] {message}")

    def showLogs(self):
        logs = "\n".join(self.connection_logs)

        if not logs:
            logs = "No connection logs available."

        QMessageBox.information(
            self,
            "SSH Connection Logs",
            logs,
        )

    def buildCredentials(self):
        host, port = self.getCurrentTarget()

        auth_method = self.auth_method_combo.currentData()

        password = None
        key_filename = None
        key_passphrase = None

        if auth_method == "password":
            password = self.password_line.text()

        elif auth_method == "private_key":
            key_filename = str(Path(self.key_file_line.text().strip()).expanduser())

            if not Path(key_filename).is_file():
                raise ValueError("The selected SSH private key does not exist.")

            key_passphrase = self.key_passphrase_line.text() or None

        else:
            raise ValueError("Select a valid authentication method.")

        return SSHConnectionCredentials(
            host=host,
            port=port,
            username=self.username_line.text().strip(),
            auth_method=auth_method,
            password=password,
            key_filename=key_filename,
            key_passphrase=key_passphrase,
        )

    def testConnection(self):
        if self.connection_worker is not None or self.is_connected:
            return

        if not (self.is_address_verified and self.is_port_verified):
            return

        try:
            credentials = self.buildCredentials()

            target = (
                credentials.host,
                credentials.port,
            )

            host_known = self._verified_target == target or self.isHostKnown(*target)

        except (ValueError, OSError, paramiko.SSHException) as exc:
            QMessageBox.warning(
                self,
                "Invalid Connection Configuration",
                str(exc),
            )
            return

        if host_known:
            self.startConnection(credentials)
        else:
            self.startVerification(credentials)

    def startVerification(self, credentials):
        self._pending_credentials = credentials

        self._connect_btn.setText(f"Connecting to ({credentials.host})")
        self._connect_btn.setEnabled(False)
        self._connect_btn.repaint()

        self.connection_status_label.setText(f"Connecting to {credentials.host}...")

        self._log_btn.hide()
        self.setFormEnabled(False)

        self.addConnectionLog(
            f"Starting host verification for " f"{credentials.host}:{credentials.port}."
        )

        self.connection_worker = ConnectionWorker(
            credentials=credentials,
            mode="verify",
            parent=self,
        )

        self.connection_worker.status_changed.connect(self._connect_btn.setText)

        self.connection_worker.finished.connect(self.onConnectionWorkerFinished)

        self.connection_worker.start()

    def startConnection(self, credentials):
        self._pending_credentials = credentials

        self._connect_btn.setText(f"Connecting to ({credentials.host})")
        self._connect_btn.setEnabled(False)
        self._connect_btn.repaint()

        self.connection_status_label.setText(f"Connecting to {credentials.host}...")

        self._log_btn.hide()
        self.setFormEnabled(False)

        self.addConnectionLog(
            f"Starting SSH connection to "
            f"{credentials.username}@{credentials.host}:"
            f"{credentials.port}."
        )

        self.connection_worker = ConnectionWorker(
            credentials=credentials,
            mode="connect",
            parent=self,
        )

        self.connection_worker.finished.connect(self.onConnectionWorkerFinished)

        self.connection_worker.start()

    def onConnectionWorkerFinished(self):
        worker = self.connection_worker

        if worker is None:
            return

        mode = worker.mode
        success = worker.success
        message = worker.message
        client = worker.client
        credentials = worker.credentials
        is_new_host = worker.is_new_host

        self.connection_worker = None
        self._pending_credentials = None

        worker.deleteLater()

        self.addConnectionLog(message)

        if self._close_when_worker_finishes:
            if mode == "connect" and success:
                self.ssh_client = client
                self.connection_credentials = credentials
                self.is_connected = True

            self.close()
            return

        if mode == "verify":

            if not success:
                self.connection_status_label.setText("Host verification failed")
                self.connection_status_label.setStyleSheet("color: #C53528;")

                self._connect_btn.setText("Retry Connection")
                self._log_btn.show()

                self.connection_failed.emit(message)

                self.setFormEnabled(True)
                self.updateButtonState()
                return

            if not is_new_host:
                self._verified_target = (
                    credentials.host,
                    credentials.port,
                )

                self.startConnection(credentials)
                return

            self._verified_target = (
                credentials.host,
                credentials.port,
            )

            self.connection_status_label.setText(
                "Host verified. Click Connect to continue."
            )
            self.connection_status_label.setStyleSheet("color: #50CD37;")

            self._connect_btn.setText("Connect")

            self.setFormEnabled(True)
            self.updateButtonState()
            return

        if success:
            self.ssh_client = client
            self.connection_credentials = credentials
            self.is_connected = True

            self._connect_btn.setText("Connected to Server")
            self._connect_btn.setStyleSheet("""
                background-color: transparent;
                border: 1px solid #1AC22D;
                color: #1AC22D;
            """)

            self.connection_status_label.setText(f"Connected to {credentials.host}")
            self.connection_status_label.setStyleSheet("color: #1AC22D;")

            self._log_btn.hide()

            self.connection_established.emit(
                self.ssh_client,
                self.connection_credentials,
            )

        else:
            self.ssh_client = None
            self.connection_credentials = None
            self.is_connected = False

            self._connect_btn.setText("Retry Connection")
            self._connect_btn.setStyleSheet("""
                background-color: transparent;
                border: 1px solid #C53528;
                color: #C53528;
            """)

            self.connection_status_label.setText("Connection failed")
            self.connection_status_label.setStyleSheet("color: #C53528;")

            self._log_btn.show()

            self.connection_failed.emit(message)

        self.setFormEnabled(not self.is_connected)
        self.updateButtonState()

    def closeEvent(self, event):
        if self.connection_worker is not None:
            self._close_when_worker_finishes = True
            self.hide()
            event.ignore()
            return

        if self.ssh_client is not None:
            try:
                self.ssh_client.close()

            except Exception as exc:
                self.addConnectionLog(f"Error closing SSH connection: {exc}")

            finally:
                self.ssh_client = None
                self.connection_credentials = None
                self.is_connected = False

        super().closeEvent(event)
