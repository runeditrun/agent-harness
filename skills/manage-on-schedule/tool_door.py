"""One request to a tool's door, and the key an owner made for their agent in one of their own tools.

pack/own-key keeps that key in <company>/creds/own-keys/<tool>: the tool's address on the first line, the key on the second. It goes to
that address only. The starter reads the same file (starter/own-key.mjs). A file that is there and cannot be used is an error, never a
reason to take another road.
"""
import json, os, re, stat, subprocess, sys, tempfile
from pathlib import Path
from urllib.parse import urlsplit

PROTOCOL = '2025-11-25'
TOOL, KEY = re.compile(r'[a-z][a-z0-9-]{0,63}'), re.compile(r'[A-Za-z0-9._~+/=-]{20,400}')


class Refused(Exception):
    """The Business or a door did not take a call; the message is its own words."""

    def __init__(self, words, status=None, code=None):
        super().__init__(words)
        self.status, self.code = status, code


def keys_folder():
    """The starter names it. Without a starter it is found by the command itself, which is run as pack/… in the company folder."""
    given = os.environ.get('RER_OWN_KEYS')
    if given:
        return Path(given)
    asked = Path(os.path.abspath(sys.argv[0]))
    pack = next((path for path in asked.parents if path.name == 'pack'), None)
    return pack and pack.parent / 'creds' / 'own-keys'


def origin_of(address):
    """https://<host> of an address as a browser shows it, else None."""
    try:
        parts = urlsplit(address.strip())
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    plain = parts.scheme == 'https' and host and re.fullmatch(r'[a-z0-9.-]+', host) and parts.username is None and port is None
    return f'https://{host}' if plain else None


def own_key(tool):
    """(address, key) where the owner keeps one here for this tool, else None."""
    folder = keys_folder()
    path = folder / tool if folder and TOOL.fullmatch(tool) else None
    if not path or not os.path.lexists(path):
        return None
    try:
        info = path.lstat()
        address, key = path.read_text().splitlines()
        private = stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
        if private and origin_of(address) == address and KEY.fullmatch(key):
            return address, key
    except (OSError, ValueError):
        pass
    raise Refused(f"the owner's own key for {tool} is on this computer and cannot be used. Only they can save it again: "
                  f'pack/own-key {tool}, in their own terminal in the company folder. No other road was tried')


def answer(text, kind):
    if 'text/event-stream' in kind:
        events = [line[5:].strip() for line in text.splitlines() if line.startswith('data:')]
        text = events[-1] if events else ''
    return json.loads(text)


def post(door, token, body, *, decode=None):
    """One POST with the bearer on stdin. A caller can check the raw reply with decode(text, status, kind)."""
    with tempfile.NamedTemporaryFile('w', prefix='door-call-', suffix='.json', delete=False) as staged:
        staged.write(json.dumps(body))
    try:
        done = subprocess.run(['curl', '-q', '-sS', '--globoff', '--max-time', '90', '-H', '@-', '-H', 'Content-Type: application/json',
                               '-H', 'Accept: application/json, text/event-stream', '-H', f'MCP-Protocol-Version: {PROTOCOL}',
                               '--data-binary', '@' + staged.name, '-w', '\n%{http_code}\n%{content_type}', '--', door],
                              input=f'Authorization: Bearer {token}\n', capture_output=True, text=True, timeout=120)
    finally:
        os.unlink(staged.name)
    if done.returncode != 0:
        raise Refused(f'curl exit {done.returncode}: {done.stderr.strip()[-300:]}')
    text, status, kind = done.stdout.rsplit('\n', 2)
    if decode is not None:
        return decode(text, status, kind)
    if not status.isdigit() or int(status) >= 400:
        code = re.search(r'"code"\s*:\s*"([a-z_]+)"', text)
        raise Refused(f'the door answered HTTP {status}: {" ".join(text.split())[:400]}', status, code and code[1])
    return answer(text, kind)
