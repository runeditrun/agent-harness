#!/usr/bin/env python3
"""Reserve local listeners and run the company's rer inside its starter seal."""

import errno
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import sys
import tempfile


# Public origin, run site, app, Miniflare entry and loopback, debug, registry.
BASE_PORTS = 7
USAGE = 'usage: tool-start.py [--helpers COUNT] CHECKOUT {setup|dev|preview} [rer flags], or tool-start.py reserve LOW[-HIGH]'


def ports(value):
    match = re.fullmatch(r'([0-9]{4,5})(?:-([0-9]{4,5}))?', value)
    if match:
        low, high = int(match[1]), int(match[2] or match[1])
        if 1024 <= low <= high <= 65535:
            return range(low, high + 1)
    raise ValueError(f'Invalid port range {value!r}; use LOW-HIGH or a single port above 1023.')


def port_text(block):
    return f'{block[0]}-{block[-1]}'


def available(port):
    # Probe both loopbacks. An already running manual listener may predate reservations.
    for family, host in ((socket.AF_INET, '127.0.0.1'), (socket.AF_INET6, '::1')):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((host, port))
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                return False
            if family != socket.AF_INET6 or error.errno not in (errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL):
                raise
    return True


def save(file, state):
    fd, staged = tempfile.mkstemp(prefix='.ports-', dir=file.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(state, stream, indent=2, sort_keys=True)
            stream.write('\n')
        os.replace(staged, file)
    finally:
        Path(staged).unlink(missing_ok=True)


def assignment(directory, seal, checkout=None, reserve=None, stop=False, width=BASE_PORTS):
    company = ports(seal['ports'])
    file = directory / 'ports.json'
    lock = os.open(directory / 'ports.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(lock, 'rb+') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            state = json.loads(file.read_text())
        except FileNotFoundError:
            state = {'tools': {}, 'manual': []}
        reserved = set()
        for value in [*seal.get('reservedPorts', []), *state['manual']]:
            block = ports(value)
            if block[0] not in company or block[-1] not in company:
                raise ValueError(f'Reservation {value} must be inside company ports {port_text(company)}.')
            reserved.update(block)
        occupied = set(reserved)
        for tool, value in state['tools'].items():
            block = ports(value)
            if (len(block) < BASE_PORTS or block[0] not in company or block[-1] not in company
                    or occupied.intersection(block)):
                raise ValueError(f'Assignment {value} for {tool} conflicts with the company port allocation or another reservation.')
            occupied.update(block)

        if reserve is not None:
            block = ports(reserve)
            if block[0] not in company or block[-1] not in company or (occupied - reserved).intersection(block):
                raise ValueError(f'Manual reservation {reserve} is outside company ports or overlaps a managed tool.')
            value = port_text(block)
            if value not in state['manual']:
                state['manual'].append(value)
                save(file, state)
            return block

        if checkout in state['tools']:
            block = ports(state['tools'][checkout])
            if len(block) < width:
                raise ValueError(f'{checkout} already holds {port_text(block)}. It needs {width} ports; resolve the existing assignment before starting it.')
            return block
        if stop:
            raise ValueError(f'No managed port assignment exists for {checkout}.')
        for low in range(company.start, company.stop - width + 1):
            block = range(low, low + width)
            if not occupied.intersection(block) and all(available(port) for port in block):
                state['tools'][checkout] = port_text(block)
                save(file, state)
                return block
        raise ValueError(f'No free contiguous block of {width} ports for {checkout} in company ports {port_text(company)}.')


def company_path(company, path):
    path = Path(path).resolve()
    if company not in path.parents:
        raise ValueError(f'{path} must be inside the company folder.')
    return path


def main(args):
    if args in ([], ['--help']):
        print(USAGE)
        return
    width = BASE_PORTS
    if args[0] == '--helpers':
        if len(args) < 4 or not re.fullmatch(r'[0-9]{1,3}', args[1]):
            raise ValueError(USAGE)
        width += int(args[1])
        args = args[2:]
    target, *command = args
    reserve = target == 'reserve' and len(command) == 1
    if not reserve and (not command or command[0] not in ('setup', 'dev', 'preview')):
        raise ValueError(USAGE)
    if os.environ.get('STARTER_SEALED') != '1' or not os.environ.get('RER_HARNESS_SETTINGS'):
        raise ValueError('Run from a sealed harness session with company ports in its starter settings.')
    settings = json.loads(Path(os.environ['RER_HARNESS_SETTINGS']).read_text())
    company = Path(settings['folder']).resolve()
    directory = company / '.rer-tools'
    if company_path(company, directory) != directory:
        raise ValueError('The company port registry must be a real directory.')
    os.umask(0o077)
    directory.mkdir(exist_ok=True)
    if reserve:
        print(port_text(assignment(directory, settings['seal'], reserve=command[0])))
        return

    checkout = company_path(company, company / target)
    if not checkout.is_dir():
        raise ValueError(f'Tool checkout does not exist: {checkout}.')
    company_home = company_path(company, settings['env']['RER_HOME'])
    npm_cache = company_path(company, company_home / 'npm')
    browser_cache = company_path(company, company / settings['env'].get('PLAYWRIGHT_BROWSERS_PATH', '.pw-browsers'))
    verb, *flags = command
    if any(flag.split('=', 1)[0] in ('--cwd', '--port', '--door') for flag in flags):
        raise ValueError('The checkout and assigned port select the direct local origin. Omit --cwd, --port and --door.')
    stop = '--stop' in flags
    if stop and verb == 'setup':
        raise ValueError('Use dev --stop or preview --stop to stop a local tool.')
    tmp = os.environ['CLAUDE_CODE_TMPDIR']
    os.chdir(checkout)
    # getcwd gives the actual directory name on case-insensitive company volumes too.
    checkout = Path.cwd().relative_to(company).as_posix()
    block = assignment(directory, settings['seal'], checkout=checkout, stop=stop, width=width)
    home = directory / str(block[0])
    if company_path(company, home) != home:
        raise ValueError('The tool rer home must be a real directory.')
    browser_home = directory / f'{block[0]}-browser'
    if company_path(company, browser_home) != browser_home:
        raise ValueError('The tool owner browser home must be a real directory.')
    browser_home.mkdir(exist_ok=True)
    env = {**os.environ, 'RER_LOCAL_PORTS': port_text(block), 'TMPDIR': tmp, 'RER_HOME': str(home),
           'npm_config_cache': str(npm_cache), 'RER_OWNER_BROWSER_HOME': str(browser_home),
           'PLAYWRIGHT_BROWSERS_PATH': str(browser_cache)}
    for key, name in {'RER_SERVERS_DIR': 'servers', 'RER_JOBS_DIR': 'jobs', 'RER_DOOR_DIR': 'door',
                      'RER_LOCAL_HOME': 'local', 'XDG_CONFIG_HOME': 'config'}.items():
        path = home / name
        if company_path(company, path) != path:
            raise ValueError(f'{key} must be a real directory in the tool rer home.')
        env[key] = str(path)
    node, rer = settings['node'], settings['rer']
    port_flags = [] if stop else ['--port', str(block[0])]
    os.execve(node, [node, rer, verb, *port_flags, *flags], env)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, KeyError, TypeError, ValueError) as error:
        sys.exit(f'tool-start.py: {error}')
