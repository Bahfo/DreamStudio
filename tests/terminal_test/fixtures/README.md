# Terminal Emulation Fixtures

Raw PTY captures used by the terminal regression tests.  They are byte exact
recordings of real applications and are replayed through the emulator to make
sure the supported escape sequences stay supported.

| File | Source | Terminal |
|------|--------|----------|
| `nano_session.bin` | GNU nano 7.2 opening an empty file | `xterm-256color`, 80x24 |
| `fastfetch_session.bin` | FastFetch system summary | `xterm-256color`, 135 columns |

The FastFetch capture was sanitised: the user name, the public address and the
weather location were replaced with documentation reserved values.  The escape
sequences and the layout are untouched.

The FastFetch capture was originally saved without the carriage returns the TTY adds to every
line feed (`onlcr`); they were restored so the file matches what the PTY delivers.
