#!/usr/bin/env python3
"""Call one of this company's tools through its door: the one plain way a manager, specialist or helper reads or writes a tool.

    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> list --scopes <scope,...>
    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> call <name> --scopes <scope,...> [--args JSON | --args-file FILE]
    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> rpc <method> --scopes <scope,...> [--params JSON | --params-file FILE]
    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> batch [--scopes <scope,...>] [--args-file FILE]

<tool> is the tool's catalogue listing (installations.list `listing`, agent-surface.json). Scopes are the ones the tool asks for.
batch makes several calls in one command, in order: one JSON object a line, {"name": "...", "arguments": {...}}, on standard
input or in FILE; {"forms": ["<call>", ...]} says how those calls are filled in, and {"business": "session.report",
"arguments": {...}} calls the Business, only if nothing above it was refused, or held where the call had no ask_owner. What an
answer above already said in the same words is not said again. Neither is what is null. Without --scopes it asks for the calls'
own names, which are HappyToHelp's scopes.
Add --door ADDRESS to use an address you already hold: it must be the door the Business gives.
It asks the Business for this computer's short access to the tool (`rer business call app.access`), which names the
tool's door. Where the owner keeps a key of their own for the tool on this computer (pack/own-key), it uses that one and never
the Business's. It sends one JSON-RPC request with the bearer given to curl on its standard input (never on a command line,
never printed) and prints the answer's result. The door applies the company's signed policy itself: its classes, caps
and the owner's approval for a customer send. Where a session reads the answer itself, one a door gives twice, as text and
as structuredContent, is printed once, as structuredContent, and `list` leaves out what a caller does not need (`rpc
tools/list` prints it all). Into a program, a pipe or a file of its own it goes whole, as the door gave it. A call the door
holds for the owner is put on their Today here, once, with the
access that made it (a tool lets no other read it); what was done is said on standard error. --no-mail, or "no_mail": true beside
"name" in a line of a batch, puts it there without a mail to them.
Exit: 0 the result, 1 the Business, the door or the tool refused (its words are printed), 2 a usage error, 3 held for the owner's yes.
"""
import argparse, json, os, shutil, subprocess, sys
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
from tool_door import Refused, own_key, post

HELD = 3


class Door(namedtuple('Door', 'token address')):
    """What opens a tool and where its calls go. Managers' own scripts take it as `token, door = access(tool, scopes)` and give both to
    post(door, token, body), so it stays that pair. `own`: the key is the owner's, not the Business's short access."""
    tool, own = '', False


def door_to(tool, token, address, own):
    door = Door(token, address)
    door.tool, door.own = tool, own
    return door


# What native_approval.reference takes from a tool's native_approval.read answer under the same name.
REFERENCE = ('business', 'owner', 'installation', 'native_owner', 'actor', 'tool', 'rule', 'decision', 'summary_sha256',
             'effect', 'policy', 'summary')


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


def batch(options):
    try:
        text = Path(options.args_file).read_text() if options.args_file else sys.stdin.read()
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        if not rows or not all(isinstance(row.get('name') or row.get('business'), str) or isinstance(row.get('forms'), list) for row in rows):
            raise ValueError('give {"name", "arguments"}, {"forms"} or {"business", "arguments"}')
        return rows
    except (OSError, ValueError, AttributeError) as error:
        refuse(f'batch reads one JSON object a line: {error}')


def access(tool, scopes):
    try:
        own = own_key(tool)
    except Refused as error:
        refuse(str(error), 1)
    if own:
        return door_to(tool, own[1], own[0] + '/mcp', True)
    rer = shutil.which('rer')
    if not rer:
        refuse('no rer on PATH for app.access')
    try:
        done = subprocess.run([rer, 'business', 'call', 'app.access', '--args', json.dumps({'seed': tool, 'scopes': scopes}), '--json'],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        refuse(f'app.access for {tool} took over 90 seconds and was stopped. Nothing reached the tool: the same command can be run again', 1)
    if done.returncode != 0:
        refuse('the Business refused app.access: ' + ' '.join((done.stdout or done.stderr).split())[:400], 1)
    granted = json.loads(done.stdout)
    if not isinstance(granted.get('access_token'), str) or not isinstance(granted.get('resource'), str):
        refuse('app.access gave no access_token and resource', 1)
    return door_to(tool, granted['access_token'], granted['resource'], False)


def send(door, body):
    """One request. What only the owner can mend is said in words they can act on."""
    try:
        return post(door.address, door.token, body)
    except Refused as error:
        starter = 'Where a starter runs, it tells them when customers wait for it, so do not ask as well'
        if door.own and error.status == '401':
            words = f'The key the owner made for you ended or was stopped, and only they can make another. {starter}'
        elif door.own and error.status == '403':
            words = 'The key the owner made for you does not open this. If the work needs it, ask them once for a key that does'
        elif error.code == 'business_may_only_ask':
            words = f'Its owner lets the Business ask there, not enter, so you need a key they make themselves. {starter}'
        else:
            raise
        raise Refused(f'{error}\n{words}: pack/skills/set-up/own-key.md. Take no other road into {door.tool}')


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


def ask(waiting, params, door):
    """What native_approval.reference takes for this approval: the tool's own business_request, else what its read says."""
    given = waiting.get('business_request')
    if not given:
        key = (params.get('arguments') or {}).get('idempotency_key')
        if not key:
            raise Refused('the call had no idempotency_key to read the approval by')
        reply = send(door, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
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


def mails_by_choice():
    """Whether this Business lets an ask go without a mail. One that does not say so would refuse the ask."""
    try:
        done = subprocess.run(['rer', 'business', 'tools', '--json'], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
        [report] = [tool for tool in json.loads(done.stdout)['tools'] if tool['name'] == 'session.report']
        return 'no_mail' in report['inputSchema']['properties']['need']['properties']
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        return False


def put_on_today(waiting, options, params, door, no_mail=False):
    """Goes on from a held call with the same access, and never makes that call again."""
    approval = waiting['approval']
    print(f"door-call: HELD, not refused. This call waits for a yes (approval {approval['id']}). Do not make it again.",
          file=sys.stderr)
    if door.own:
        # Only the owner's own sign-in in the tool answers this one: the Business cannot read what their own agent asked.
        print(f"door-call: it waits for the owner in the tool, at {approval['url']}. Say in your report that it waits there.", file=sys.stderr)
        return
    asked = need = None
    try:
        asked = ask(waiting, params, door)
        found = business('native_approval.reference', asked)
        need = found['need']
        if no_mail and mails_by_choice():
            need = {**need, 'no_mail': True}
        elif no_mail:
            print('door-call: this Business has no `no_mail` yet, so the owner may get a mail for it.', file=sys.stderr)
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
    parser.add_argument('action', choices=('list', 'call', 'rpc', 'batch'))
    parser.add_argument('name', nargs='?')
    parser.add_argument('--scopes', help='comma-separated scopes the tool asks for')
    parser.add_argument('--session', help="your session's name at the Business, for a held call; the runner's own is known")
    parser.add_argument('--no-mail', action='store_true', help='a held call goes on their Today without a mail')
    parser.add_argument('--door', help='an address you hold for this tool; it must be the door the Business gives')
    given = parser.add_mutually_exclusive_group()
    given.add_argument('--args')
    given.add_argument('--args-file')
    given.add_argument('--params')
    given.add_argument('--params-file')
    options = parser.parse_args()
    rows = batch(options) if options.action == 'batch' else None
    if not options.scopes and not rows:
        refuse('--scopes is needed')
    asked = options.scopes.split(',') if options.scopes else [row['name'] for row in rows if 'name' in row]
    method, params = request(options) if not rows else (None, None)
    if rows and all('business' in row for row in rows):  # a report sent again by itself enters no tool
        return max([to_business(row, '') for row in rows])
    door = access(options.tool, list(dict.fromkeys(scope.strip() for scope in asked if scope.strip())))
    if options.door and door_of(options.door) != door.address:
        refuse(f'--door is not the door this company has for {options.tool} ({door.address})')
    if not rows:
        return one(options, method, params, door)
    ended, said, stop = [], set(), ''
    for row in rows:
        ended.append(several(options, row, door, said) if 'business' not in row else to_business(row, stop))
        # The report was written before the answers: it knows of a yes to wait for only where the call itself asked for one.
        if ended[-1] == 1:
            stop = 'a call above was refused'
        elif ended[-1] == HELD and not (row.get('arguments') or {}).get('ask_owner'):
            stop = stop or "a call above waits for the owner's yes, and it did not ask for one. Say so in your report"
    return next((code for code in (1, HELD) if code in ended), 0)


def one(options, method, params, door):
    try:
        reply = send(door, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
    except Refused as error:
        refuse(str(error), 1)
    if 'error' in reply:
        print(json.dumps(reply['error'], indent=1))
        return 1
    result = reply.get('result')
    print(json.dumps(result, indent=1) if read_by_program() else json.dumps(once(result, options.action == 'list'), ensure_ascii=False))
    waiting = held(result)
    if waiting:
        put_on_today(waiting, options, params, door, options.no_mail)
        return HELD
    return 1 if isinstance(result, dict) and result.get('isError') else 0


def say(name, value):
    print(f'## {name}\n{json.dumps(value, ensure_ascii=False)}', flush=True)


def to_business(row, stop):
    if stop:
        print(f"## {row['business']}\nnot sent: {stop}", flush=True)
        return 0
    try:
        given = row.get('arguments') or {}
        saved = business(row['business'], given)
        say(row['business'], {key: value for key, value in saved.items() if key not in given or given[key] != value})
        return 0
    except (Refused, ValueError) as error:
        print(f"## {row['business']}\ndoor-call: {error}", flush=True)
        return 1


def new_only(value, said):
    """The value without what an answer above already gave: a longer listed thing keeps its number or id, a longer text says so.
    What is null is left out, and so is a time in milliseconds that stands beside itself in words (at, at_iso)."""
    if isinstance(value, dict):
        return {key: new_only(item, said) for key, item in value.items() if item is not None and not value.get(f'{key}_iso')}
    if isinstance(value, str):
        if len(value) <= 60 or value not in said:
            said.add(value)
            return value
        return '(as above)'
    if not isinstance(value, list):
        return value
    rows = []
    for item in value:
        name = next((key for key in ('number', 'id') if isinstance(item, dict) and key in item), None)
        words = json.dumps(item, sort_keys=True) if name else ''
        rows.append({name: item[name], 'as_above': True} if words and words in said else new_only(item, said))
        if len(words) > 120:
            said.add(words)
    return rows


def several(options, row, door, said):
    """One line of a batch, answered under its name: its structured content where it has one."""
    method, params = ('tools/list', {}) if 'forms' in row else ('tools/call', {'name': row['name'], 'arguments': row.get('arguments') or {}})
    try:
        reply = send(door, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})
    except Refused as error:
        print(f"## {row.get('name', 'forms')}\ndoor-call: {error}", flush=True)
        return 1
    result = reply.get('result')
    if not isinstance(result, dict):
        say(row.get('name', 'forms'), reply.get('error'))
        return 1
    if 'forms' in row:
        for tool in result.get('tools', []):
            if tool['name'] in row['forms']:
                say(tool['name'] + ', its form', {'does': tool.get('description'), 'takes': tool.get('inputSchema')})
        return 0
    waiting = held(result)
    plain = not waiting and not result.get('isError') and 'structuredContent' in result
    say(row['name'], new_only(result['structuredContent'], said) if plain else once(result))
    if waiting:
        put_on_today(waiting, options, params, door, options.no_mail or row.get('no_mail') is True)
        return HELD
    return 1 if result.get('isError') else 0


if __name__ == '__main__':
    sys.exit(main())
