#!/usr/bin/env python3
"""Call one of this company's tools through its door: the one plain way a manager, specialist or helper reads or writes a tool.

    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> list --scopes <scope,...>
    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> call <name> --scopes <scope,...> [--args JSON | --args-file FILE]
    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> rpc <method> --scopes <scope,...> [--params JSON | --params-file FILE]

<tool> is the tool's catalogue listing (installations.list `listing`, agent-surface.json). Scopes are the ones the tool asks for.
Add --door ADDRESS to use an address you already hold: it must be the door the Business gives.
It asks the Business for this computer's short access to the tool (`rer business call app.access`), which names the
tool's door, sends one JSON-RPC request with the bearer given to curl on its standard input (never on a command line,
never printed) and prints the answer's result. The door applies the company's signed policy itself: its classes, caps
and the owner's approval for a customer send.
Exit: 0 the result, 1 the Business or the door refused (its words are printed), 2 a usage error.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

PROTOCOL = '2025-11-25'


def refuse(words, code=2):
    print(f'door-call: {words}', file=sys.stderr)
    sys.exit(code)


def door_of(address):
    address = address.strip().rstrip('/')
    return address if address.endswith('/mcp') else address + '/mcp'


def request(options):
    if options.action == 'list':
        return 'tools/list', {}
    if options.action == 'call':
        if not options.name:
            refuse('call needs the tool name, for example: door-call.py stump call stump.items.list --scopes items:read')
        arguments = json.loads(Path(options.args_file).read_text()) if options.args_file else json.loads(options.args or '{}')
        return 'tools/call', {'name': options.name, 'arguments': arguments}
    if not options.name:
        refuse('rpc needs the JSON-RPC method')
    params = json.loads(Path(options.params_file).read_text()) if options.params_file else json.loads(options.params or '{}')
    return options.name, params


def access(tool, scopes):
    rer = shutil.which('rer')
    if not rer:
        refuse('no rer on PATH for app.access')
    done = subprocess.run([rer, 'business', 'call', 'app.access', '--args', json.dumps({'seed': tool, 'scopes': scopes}), '--json'],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
    if done.returncode != 0:
        refuse('the Business refused app.access: ' + ' '.join((done.stdout or done.stderr).split())[:400], 1)
    granted = json.loads(done.stdout)
    if not isinstance(granted.get('access_token'), str) or not isinstance(granted.get('resource'), str):
        refuse('app.access gave no access_token and resource', 1)
    return granted['access_token'], granted['resource']


def answer(text, kind):
    if 'text/event-stream' in kind:
        events = [line[5:].strip() for line in text.splitlines() if line.startswith('data:')]
        text = events[-1] if events else ''
    return json.loads(text)


def post(door, token, body):
    with tempfile.NamedTemporaryFile('w', prefix='door-call-', suffix='.json', delete=False) as staged:
        staged.write(json.dumps(body))
    try:
        done = subprocess.run(['curl', '-q', '-sS', '--max-time', '90', '-H', '@-', '-H', 'Content-Type: application/json',
                               '-H', 'Accept: application/json, text/event-stream', '-H', f'MCP-Protocol-Version: {PROTOCOL}',
                               '--data-binary', '@' + staged.name, '-w', '\n%{http_code}\n%{content_type}', door],
                              input=f'Authorization: Bearer {token}\n', capture_output=True, text=True, timeout=120)
    finally:
        os.unlink(staged.name)
    if done.returncode != 0:
        refuse(f'curl exit {done.returncode}: {done.stderr.strip()[-300:]}', 1)
    text, status, kind = done.stdout.rsplit('\n', 2)
    if not status.isdigit() or int(status) >= 400:
        refuse(f'the door answered HTTP {status}: {" ".join(text.split())[:400]}', 1)
    return answer(text, kind)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Call one of this company's tools through its door.")
    parser.add_argument('tool')
    parser.add_argument('action', choices=('list', 'call', 'rpc'))
    parser.add_argument('name', nargs='?')
    parser.add_argument('--scopes', required=True, help='comma-separated scopes the tool asks for')
    parser.add_argument('--door', help='an address you hold for this tool; it must be the door the Business gives')
    given = parser.add_mutually_exclusive_group()
    given.add_argument('--args')
    given.add_argument('--args-file')
    given.add_argument('--params')
    given.add_argument('--params-file')
    options = parser.parse_args()
    method, params = request(options)
    token, door = access(options.tool, [s.strip() for s in options.scopes.split(',') if s.strip()])
    if options.door and door_of(options.door) != door:
        refuse(f'--door is not the door the Business gives for {options.tool} ({door})')
    reply = post(door, token, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
    if 'error' in reply:
        print(json.dumps(reply['error'], indent=1))
        return 1
    print(json.dumps(reply.get('result'), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
