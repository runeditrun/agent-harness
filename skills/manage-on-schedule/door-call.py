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
and the owner's approval for a customer send. Where a session reads the answer itself, one a door gives twice, as text and
as structuredContent, is printed once, as structuredContent, and `list` leaves out what a caller does not need (`rpc
tools/list` prints it all). Into a program, a pipe or a file of its own it goes whole, as the door gave it. A call the door
holds for the owner is put on their Today here, once, with the
access that made it (a tool lets no other read it); what was done is said on standard error.
Exit: 0 the result, 1 the Business or the door refused (its words are printed), 2 a usage error, 3 held for the owner's yes.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

PROTOCOL = '2025-11-25'
HELD = 3
# What native_approval.reference takes from a tool's native_approval.read answer under the same name.
REFERENCE = ('business', 'owner', 'installation', 'native_owner', 'actor', 'tool', 'rule', 'decision', 'summary_sha256',
             'effect', 'policy', 'summary')


class Refused(Exception):
    """The Business or a door did not take a call; the message is its own words."""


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
        raise Refused(f'curl exit {done.returncode}: {done.stderr.strip()[-300:]}')
    text, status, kind = done.stdout.rsplit('\n', 2)
    if not status.isdigit() or int(status) >= 400:
        raise Refused(f'the door answered HTTP {status}: {" ".join(text.split())[:400]}')
    return answer(text, kind)


def business(tool, arguments):
    """One call to the Business. The arguments go in on standard input: they can hold a customer's words."""
    done = subprocess.run(['rer', 'business', 'call', tool, '--args-file', '-', '--json'], input=json.dumps(arguments),
                          capture_output=True, text=True, timeout=90)
    if done.returncode != 0:
        raise Refused(f'{tool}: ' + ' '.join((done.stdout or done.stderr).split())[:600])
    return json.loads(done.stdout)


def read_by_program():
    """Claude's own shell gives a command one file for its output and its errors; a script, a pipe or `> file` parts them. A program
    may read either form of an answer, so it gets both."""
    try:
        return not os.path.samestat(os.fstat(1), os.fstat(2))
    except OSError:
        return True


def once(result, listing=False):
    """The result without what it says twice, or what a list says that no caller needs: all of it is read, and paid for."""
    if not isinstance(result, dict):
        return result
    if listing:
        tools = [{**{key: value for key, value in tool.items() if key != 'outputSchema'},
                  **({'_meta': {key: value for key, value in tool['_meta'].items() if key != 'com.runeditrun/clauses'}}
                     if isinstance(tool.get('_meta'), dict) else {})} for tool in result.get('tools', [])]
        return {**result, 'tools': tools}
    try:
        [said] = result['content']
        same = said['type'] == 'text' and json.loads(said['text']) == result['structuredContent']
    except (KeyError, TypeError, ValueError):
        same = False
    return {key: value for key, value in result.items() if key != 'content'} if same else result


def held(result):
    """The door's own account of a call that waits for a person, or None for any other answer."""
    error = ((result.get('_meta') or {}).get('com.runeditrun/error') if isinstance(result, dict) else None) or {}
    waits = error.get('code') == 'approval_required' and isinstance(error.get('approval'), dict) and error['approval'].get('id')
    return error if waits else None


def ask(waiting, params, door, token):
    """What native_approval.reference takes for this approval: the tool's own business_request, else what its read says."""
    given = waiting.get('business_request')
    if not given:
        key = (params.get('arguments') or {}).get('idempotency_key')
        if not key:
            raise Refused('the call had no idempotency_key to read the approval by')
        reply = post(door, token, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                                   'params': {'name': 'native_approval.read', 'arguments': {'idempotency_key': key}}})
        read = (reply.get('result') or {}).get('structuredContent')
        if not read:
            raise Refused('native_approval.read: ' + json.dumps(reply)[:400])
        given = read.get('business_request')
        if not given:
            approval = waiting['approval']
            return {**{name: read[name] for name in REFERENCE if name in read},
                    'id': approval['id'], 'url': approval['url'], 'expires_at': approval['expires_at']}
    return given['arguments']


def put_on_today(waiting, options, params, door, token):
    """Goes on from a held call with the same access, and never makes that call again."""
    approval = waiting['approval']
    print(f"door-call: HELD, not refused. This call waits for a yes (approval {approval['id']}). Do not make it again.",
          file=sys.stderr)
    asked = need = None
    try:
        asked = ask(waiting, params, door, token)
        found = business('native_approval.reference', asked)
        need = found['need']
        session = options.session or os.environ.get('RER_SESSION') or next(
            (row['session'] for row in business('read_handover', {})['sessions'] if row['state'] in ('started', 'working')), None)
        if not session:
            raise Refused('no session of this computer is open to report it in')
        # session.report keeps each ask under its action, which names the approval: several held calls stand side by side.
        words = f'Something I prepared in {options.tool} waits for your yes. It is on your Today.'
        saved = business('session.report', {'session': session, 'state': 'working', 'words': words, 'need': need})
        if not saved.get('need'):
            raise Refused('session.report kept no ask: ' + json.dumps(saved)[:400])
    except (Refused, ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError) as error:
        words = str(error) if isinstance(error, Refused) else f'an answer that could not be used ({type(error).__name__})'
        print(f"door-call: putting it on the owner's Today did not go through: {words}", file=sys.stderr)
        report = 'session.report under your own session, state working'
        if need:
            left = f'pass this need, unchanged, to {report}: {json.dumps(need)}'
        elif asked:
            left = ('unless that says the approval is over, do any step it names, then pass these arguments, unchanged, to '
                    f'native_approval.reference, and the need it returns to {report}: {json.dumps(asked)}')
        else:
            left = (f"if the owner must answer this one, ask them with {report}: a need of kind company_review, its page the tool's "
                    'address in installations.list, its rule why the tool holds the call, its because where in the tool it waits')
        print(f'door-call: {left}', file=sys.stderr)
        return
    print(f"door-call: it stands on the owner's Today now, reported in session {session}"
          + (', with its exact words' if found.get('quote') else '') + (f", until {found['act_by']}" if found.get('act_by') else '')
          + '. Nothing more is needed to ask for it.', file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Call one of this company's tools through its door.")
    parser.add_argument('tool')
    parser.add_argument('action', choices=('list', 'call', 'rpc'))
    parser.add_argument('name', nargs='?')
    parser.add_argument('--scopes', required=True, help='comma-separated scopes the tool asks for')
    parser.add_argument('--session', help="your session's name at the Business, for a held call; the runner's own is known")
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
    try:
        reply = post(door, token, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
    except Refused as error:
        refuse(str(error), 1)
    if 'error' in reply:
        print(json.dumps(reply['error'], indent=1))
        return 1
    result = reply.get('result')
    print(json.dumps(result, indent=1) if read_by_program() else json.dumps(once(result, options.action == 'list'), ensure_ascii=False))
    waiting = held(result)
    if waiting:
        put_on_today(waiting, options, params, door, token)
        return HELD
    return 0


if __name__ == '__main__':
    sys.exit(main())
