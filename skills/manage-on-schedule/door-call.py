#!/usr/bin/env python3
"""Call one of this company's tools through its door: the one plain way a manager, specialist or helper reads or writes a tool.

    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> list --scopes <scope,...>
    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> call <name> --scopes <scope,...> [--args JSON | --args-file FILE]
    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> rpc <method> --scopes <scope,...> [--params JSON | --params-file FILE]
    python3 -I pack/skills/manage-on-schedule/door-call.py <tool> batch [--scopes <scope,...>] [--args-file FILE]

<tool> is the tool's catalogue listing (installations.list `listing`, agent-surface.json). Scopes are the ones the tool asks for.
batch makes several calls in one command, in order: one JSON object a line, {"name": "...", "arguments": {...}}, on standard
input or in FILE; {"forms": ["<call>", ...]} says how those calls are filled in, and {"business": "session.report",
"arguments": {...}} calls the Business, only after success or an expected hold reported without uncertainty. Without
--scopes, batch asks for the calls' names. Give --scopes when the tool uses different names. Forms show what this access
can see and grant nothing. Batch keeps structured values intact and names the receipt without naming the people on it.
Add --door ADDRESS to use an address you already hold: it must be the door the Business gives.
It asks the Business for this computer's short access to the tool (`rer business call app.access`), which names the
tool's door. Where the owner keeps a key of their own for the tool on this computer (pack/own-key), it uses that one and never
the Business's. It sends one JSON-RPC request with the bearer given to curl on its standard input (never on a command line,
never printed) and prints the answer's result. The door applies the company's signed policy itself: its classes, caps
and the owner's approval for a customer send. Where a session reads the answer itself, one a door gives twice, as text and
as structuredContent, is printed once, as structuredContent, and `list` leaves out what a caller does not need (`rpc
tools/list` prints it all). Into a program, a pipe or a file of its own it goes whole, as the door gave it. A call the door
holds for the owner is reported with the access that made it. Check standard error for the receipt.
--no-mail, or "no_mail": true beside "name" in a batch, puts a held call on Today without a mail. Where that cannot be had, it
is not put there at all: it stays held in the tool, and standard error says so.
Exit: 0 the result, 1 a failure or uncertain receipt, 2 a usage error, 3 the tool held the call.
"""
import argparse, json, os, re, shutil, subprocess, sys
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
from tool_door import Refused, origin_of, own_key, post

HELD = 3
UNRESOLVED_HOLD = object()  # A prepared report cannot assume what became of this call.
CODE, FIELD = re.compile(r'[a-z][a-z0-9_]{0,79}'), re.compile(r'[A-Za-z0-9_.\[\]]{1,80}')
TIME = re.compile(r'\d{4}-\d\d-\d\dT[0-9:.]{5,12}(Z|[+-]\d\d:\d\d)')
PLAIN = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,79}')
UNTAKEN = 'session.report did not take these arguments: '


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


def mails_anyway(row, no_mail):
    """Why a call or report that asks for no mail could mail the owner all the same, or None. Found before anything is sent."""
    given = row.get('arguments') if isinstance(row.get('arguments'), dict) else {}
    own = given.get('need') if row.get('business') == 'session.report' and isinstance(given.get('need'), dict) else {}
    if 'no_mail' in row and ('name' not in row or not isinstance(row['no_mail'], bool)):
        return '`no_mail` is true or false beside "name". In a report of your own it goes inside `need`'
    if no_mail and own and own.get('no_mail') is not True:
        return '--no-mail is for held calls. In a report of your own put "no_mail": true inside `need`'
    asked = own if own.get('no_mail') is True else given if 'name' in row and (no_mail or row.get('no_mail')) else {}
    if asked.get('runs_out_at'):
        return '`runs_out_at` mails the owner even with `no_mail`. For no mail leave it out and put the hour in the words'
    return None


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


def saved_check(given):
    """The command that can show that a report was saved, or None. It never shows that one was not: the Business leaves a question that
    a standing rule of the owner answered off its list, and gives only the newest state of each session."""
    need = given.get('need')
    if isinstance(need, dict):
        call, rows, match = 'decision.inventory', 'needs', {key: need.get(key) for key in ('kind', 'request_id')}
        if need.get('kind') == 'decision':  # One ticket can carry two questions, of different classes.
            match['class'] = need.get('class')
    else:
        call, rows, match = 'read_handover', 'sessions', {key: given.get(key) for key in ('session', 'state')}
    if not all(isinstance(value, str) and PLAIN.fullmatch(value) for value in match.values()):
        return None
    test = ' and '.join(f'x["{key}"]=="{value}"' for key, value in match.items())
    return f"""rer business call {call} --json | python3 -I -c 'import json,sys; n=json.load(sys.stdin)["{rows}"]; print(len(n), [x for x in n if {test}])'"""


class ReportProblem(Exception):
    """A failed command can still have saved the report."""

    def __init__(self, given, outcome='receipt unknown'):
        request = given['need'].get('request_id') if isinstance(given.get('need'), dict) else None
        where = f"session {given.get('session', '(unnamed)')}" + (f', request {request}' if request else '')
        # A report door-call made itself, for a held call, has no words of the session's to say again.
        self.held = f'session.report {outcome}. Do not replay the report. Check read_handover for {where}.'
        check = saved_check(given) if outcome.startswith('receipt unknown') else None
        shown = ('Your question in the brackets: it was saved, and an `answer` or `withdrawn` there settles it. Anything else, empty brackets too, '
                 'proves nothing: one that a standing rule answered is not listed. Then say in your finished report that you could not confirm '
                 'that the question was saved.' if given.get('need') else
                 'A row whose `at` is from this attempt: it was saved. Anything else proves nothing: a later report takes its place there.')
        super().__init__(f'session.report {outcome}: it may have been saved, so never send it again. To see if it was, run once\n{check}\n{shown}'
                         if check else self.held)


def untaken(reply):
    """The arguments its form did not take, by name, and whether there can be others. A newer rer lists up to ten in `fields`, and gives
    no message when it withheld a name. An older one drops that list, so the start of each problem in its message is read. rer cuts that at
    500 characters."""
    message, names = reply.get('message'), reply.get('fields')
    told = message[len(UNTAKEN):].split('; ') if isinstance(message, str) and message.startswith(UNTAKEN) else []
    if isinstance(names, list):
        return names, not told or len(names) >= 10
    if told:
        return [part.split(': ')[0] for part in told if not part.startswith('this tool takes ')], message.endswith('…')
    return [reply.get('path')], False


class ReportRefused(Refused):
    """The Business saved nothing of a report. `fact` is that alone, for a report door-call made itself."""

    def __init__(self, fact, advice, code):
        super().__init__(f'{fact} {advice}', code=code)
        self.fact = fact


def mending(given, names, partial):
    """What may be done about a report that was not right. That it asked for no mail is known here; what the owner wants is not."""
    need = given.get('need') if isinstance(given.get('need'), dict) else {}
    if partial:
        return 'What you sent was not right, and this may not name all of it: do not send it again on this list.'
    if given.get('withdraw'):
        return 'What you sent was not right. It also took something back: do not send it again. Check open_asks.'
    if need.get('no_mail') is True and (need.get('kind') == 'cannot_wait' or 'need.no_mail' in names):
        return ('The Business takes no `no_mail` on this ask, and without it the ask can mail the owner. If they want no mail, do not send '
                'it again: put the matter in your report and next brief. Only if they take mail, leave `no_mail` out, mend anything else '
                'it names, and send it once more.')
    if need.get('no_mail'):
        return ('What you sent was not right: mend what it names, or leave that out, and send it once more. Keep `"no_mail": true`: '
                'leaving it out can mail the owner.')
    return 'What you sent was not right: mend what it names, or leave that out, and send it once more.'


def refused_unsaved(done, reply, given):
    """The Business's own answer that it did not take the report: rer exits 1 and prints the tool's refusal, never with reported_at.
    Only its code and the fields it names are repeated, since its words can quote what was sent. Only a refusal of what was sent
    can be mended: arguments its form does not take, or a refusal without the `reading` Platform gives every other (a matter
    taken back, a Pause, a request asked otherwise, this computer's access), which the same report would meet again."""
    if done.returncode != 1 or reply.get('status') not in ('refused', 'invalid_arguments', 'action_not_granted') or 'reported_at' in reply:
        return None
    code, malformed = reply.get('code'), reply['status'] == 'invalid_arguments'
    if not isinstance(code, str) or not CODE.fullmatch(code):
        return None
    names, more = untaken(reply) if malformed else ([reply.get('path')], False)
    safe = [name for name in names if isinstance(name, str) and FIELD.fullmatch(name)]
    named = ' at ' + ', '.join(safe) if safe else ''
    fact = f'session.report refused ({code}{named}). The Business saved nothing of it.'
    if malformed or reply['status'] == 'refused' and 'reading' not in reply:
        return ReportRefused(fact, mending(given, safe, malformed and (more or len(safe) < len(names))), code)
    until = reply.get('runs_out_at')
    if isinstance(until, str) and TIME.fullmatch(until):
        fact += f' The tool gave a deadline of {until}.'
    return ReportRefused(fact, 'This answers the matter, not your words: never send it again, under this request_id or another.', code)


def report_object(text):
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def same_ask(wanted, kept):
    """Match the ask as the Business stores it. Older replies can omit everything except its key."""
    key = 'request_id' if wanted.get('request_id') else 'action'
    if not wanted.get(key) or key not in kept:
        return False
    expected = wanted.copy()
    # Without a supplied decision ID, two different proposals can have the same button.
    plain = ('action', 'words', 'because', 'default') if key == 'action' and wanted.get('kind') == 'decision' else ('action',)
    for field in plain:
        if isinstance(wanted.get(field), str) and wanted[field] != kept.get(field):
            expected[field] = ' '.join(wanted[field].split())
    # The Business supplies its own button for a bound policy proposal.
    if wanted.get('class') == 'policy_revision' and wanted.get('policy_revision') and wanted['policy_revision'] == kept.get('policy_revision'):
        expected.pop('action', None)
    page = wanted.get('page')
    if isinstance(page, str):
        if origin_of(page) == page and kept.get('page') == page + '/':
            expected['page'] = page + '/'
        if '/native-approvals/' in page:
            expected['native_reference'] = page.rsplit('/', 1)[-1]
    fields = {'kind', 'class', 'request_id', *plain, 'page', 'rule', 'native_reference', 'policy_revision'}
    return all(expected[k] == kept[k] for k in fields & expected.keys() & kept.keys())


def report_receipt(done, given):
    # Read only the Business envelope, never a code quoted in a message, tool result or customer text.
    reply, diagnostic = report_object(done.stdout), report_object(done.stderr)
    changed = False
    for answer in (reply, diagnostic):
        error = answer.get('error')
        for part in (answer, error, error.get('data') if isinstance(error, dict) else None):
            if not isinstance(part, dict):
                continue
            if part.get('code') == 'session_report_committed':
                at = part.get('reported_at') or answer.get('reported_at')
                when = f' at {at}' if at else ''
                raise ReportProblem(given, f'was saved{when}. A later step failed (session_report_committed)')
            changed |= part.get('code') == 'session_changed'
    if changed:
        raise Refused('session.report refused (session_changed)')
    refusal = refused_unsaved(done, reply, given)
    if refusal:
        raise refusal
    if done.returncode or any(row.get('isError') or row.keys() & {'error', 'status', 'http_status', 'code'} for row in (reply, diagnostic)):
        raise ReportProblem(given)
    if any(reply[key] != given[key] for key in ('session', 'state') if key in reply and key in given):
        raise ReportProblem(given, 'receipt unknown (different session or state)')

    # Older replies can echo the state or ask without a timestamp. A save alone doesn't confirm an ask.
    wanted, kept, at = given.get('need'), reply.get('need'), reply.get('reported_at')
    if not wanted:
        if not kept and not reply.get('need_dropped') and (at or given.get('state') and given['state'] == reply.get('state')):
            return reply
        raise ReportProblem(given)
    if isinstance(wanted, dict) and isinstance(kept, dict) and not reply.get('need_dropped') and same_ask(wanted, kept):
        # Not now is explicit. Otherwise the same mail state can mean processing, executed or rejected.
        mail = reply.get('owner_mail')
        if not reply.get('put_away') and isinstance(mail, dict) and mail.get('state') == 'not_waiting':
            when = f' at {at}' if at else ''
            raise ReportProblem(given, f'was saved{when}. Today did not count this ask as waiting. '
                                'Check open_asks and, for a held call, held_call_answers if available. '
                                'If still unclear, check tool status only. Do not assume an answer or repeat the action')
        return reply
    if at:
        raise ReportProblem(given, f'was saved at {at} without confirmation of this ask')
    raise ReportProblem(given)


def business(tool, arguments):
    """One call to the Business. The arguments go in on standard input: they can hold a customer's words."""
    try:
        done = subprocess.run(['rer', 'business', 'call', tool, '--args-file', '-', '--json'], input=json.dumps(arguments),
                              capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        if tool != 'session.report':
            raise
        raise ReportProblem(arguments, f'receipt unknown ({type(error).__name__})') from error
    if tool == 'session.report':
        return report_receipt(done, arguments)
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


def put_on_today(waiting, options, params, door, no_mail=False):
    """Goes on from a held call with the same access, and never makes that call again."""
    approval = waiting['approval']
    print(f"door-call: HELD, not refused. The tool requested approval {approval['id']}. Do not make the call again.",
          file=sys.stderr)
    if door.own:
        # Only the owner's own sign-in in the tool answers this one: the Business cannot read what their own agent asked.
        print(f"door-call: it waits for the owner in the tool, at {approval['url']}. Say in your report that it waits there.", file=sys.stderr)
        return False
    asked = need = None
    try:
        asked = ask(waiting, params, door)
        if asked.get('id', approval['id']) != approval['id']:
            print('door-call: The request names another approval. Check the original call’s status only.', file=sys.stderr)
            return False
        found = business('native_approval.reference', asked)
        if any(asked[k] != found[k] for k in ('business', 'installation', 'id') if k in asked and k in found):
            print('door-call: The Business returned another reference. Check the original call’s status only.', file=sys.stderr)
            return False
        need = found['need']
        if not isinstance(need, dict) or not need:
            raise Refused('native_approval.reference gave no ask')
        if no_mail:
            # A Business that does not know `no_mail` refuses the ask and saves nothing, so it needs no asking first.
            need = {**need, 'no_mail': True}
            if need.get('runs_out_at'):
                fact = f"The tool gave a deadline of {need['runs_out_at']}, and an ask with one mails the owner."
                raise ReportRefused(fact, '', 'deadline')
        session = options.session or os.environ.get('RER_SESSION') or next(
            (row['session'] for row in business('read_handover', {})['sessions'] if row['state'] in ('started', 'working')), None)
        if not session:
            raise Refused('no session of this computer is open to report it in')
        # session.report keeps each ask under its action, which names the approval: several held calls stand side by side.
        words = f'Something I prepared in {options.tool} was held for approval.'
        saved = business('session.report', {'session': session, 'state': 'working', 'words': words, 'need': need})
    except ReportProblem as error:
        print(f"door-call: {error.held} Approval {approval['id']}.", file=sys.stderr)
        return False
    except (Refused, ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError) as error:
        refused = no_mail and isinstance(error, ReportRefused)
        words = error.fact if refused else str(error) if isinstance(error, Refused) else f'an answer that could not be used ({type(error).__name__})'
        print(f"door-call: putting it on the owner's Today did not go through: {words}", file=sys.stderr)
        if no_mail:
            only = 'File nothing else for it.' if refused else 'Anything filed for it without `no_mail`, or with an hour, can mail the owner.'
            print(f"door-call: this put nothing on Today and sent no mail. The call still waits in the tool, at {approval['url']}. {only} "
                  'Your report and next brief say what waits, in which tool and until when.', file=sys.stderr)
        if need and not refused:
            print(f'door-call: unfiled need: {json.dumps(need)}', file=sys.stderr)
        elif asked and not need:
            print(f'door-call: native_approval.reference arguments: {json.dumps(asked)}', file=sys.stderr)
        return False
    mail = saved.get('owner_mail')
    if saved.get('put_away'):
        note = 'The owner chose Not now. This approves nothing. Go on without it and do not ask again.'
    elif isinstance(mail, dict) and mail.get('state') in ('today_only', 'queued', 'already', 'uncertain'):
        note = 'Today listed it as waiting when reported. This does not confirm mail delivery, approval or execution.'
    else:
        note = 'Check open_asks in read_handover before assuming it waits on Today.'
    if found.get('act_by') and not saved.get('put_away'):
        note += f" The reference gave a deadline of {found['act_by']}."
    print(f'door-call: The Business saved the ask in session {session}. {note}', file=sys.stderr)
    return True


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Call one of this company's tools through its door.")
    parser.add_argument('tool')
    parser.add_argument('action', choices=('list', 'call', 'rpc', 'batch'))
    parser.add_argument('name', nargs='?')
    parser.add_argument('--scopes', help='comma-separated scopes the tool asks for')
    parser.add_argument('--session', help="your session's name at the Business, for a held call; the runner's own is known")
    parser.add_argument('--no-mail', action='store_true', help='request no mail when reporting a held call')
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
    for row in rows or ([params] if method == 'tools/call' and isinstance(params, dict) else []):
        loud = mails_anyway(row, options.no_mail)
        if loud:
            refuse(f'nothing was sent. {loud}')
    door = None
    if not rows or any('business' not in row for row in rows):
        door = access(options.tool, list(dict.fromkeys(scope.strip() for scope in asked if scope.strip())))
        if options.door and door_of(options.door) != door.address:
            refuse(f'--door is not the door this company has for {options.tool} ({door.address})')
    if not rows:
        return one(options, method, params, door)
    status, stop = 0, ''
    for row in rows:
        code = to_business(row, stop) if 'business' in row else several(options, row, door)
        # The report was written before the answers: it knows of a yes to wait for only where the call itself asked for one.
        if code == 1:
            status, stop = 1, 'check the preceding call before reporting'
        elif code in (HELD, UNRESOLVED_HOLD):
            status = status or HELD
            if code is UNRESOLVED_HOLD:
                stop = stop or "check the held call's status before reporting"
            elif not stop and not (row.get('arguments') or {}).get('ask_owner'):
                stop = "the tool held a call that did not ask for approval. Account for that in your report"
    return status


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
    print(f'## {name}', json.dumps(value, ensure_ascii=False, separators=(',', ':')), sep='\n', flush=True)


def to_business(row, stop):
    given = row.get('arguments') or {}
    if stop:
        print(f"## {row['business']}\nnot sent: {stop}", flush=True)
        if row['business'] == 'session.report' and isinstance(given.get('need'), dict):
            say('unsent need', labels(given['need'], ('kind', 'class', 'request_id', 'action')))
        return 0
    try:
        saved = business(row['business'], given)
        say(row['business'], {key: value for key, value in saved.items() if key not in given or given[key] != value})
        return 0
    except (ReportProblem, Refused, ValueError) as error:
        print(f"## {row['business']}\ndoor-call: {error}", flush=True)
        return 1


def labels(source, keys, prefix=''):
    """Keep only named text fields. Receipts also identify people and forms may carry private metadata."""
    return {key: source[prefix + key] for key in keys if isinstance(source.get(prefix + key), str)}


def several(options, row, door):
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
        if result.get('isError'):
            say('forms', result.get('content'))
            return 1
        missing = list(row['forms'])
        for tool in result.get('tools', []):
            if tool['name'] in missing:
                fields = labels(tool.get('_meta') or {}, ('scope', 'proof', 'proof-kind'), 'com.runeditrun/')
                say(tool['name'] + ', its form', {'does': tool.get('description'), 'takes': tool.get('inputSchema'), **fields})
                missing = [name for name in missing if name != tool['name']]
        if missing:
            say('forms not listed', missing)
        return 0
    waiting = held(result)
    plain = not waiting and not result.get('isError') and 'structuredContent' in result
    meta = result.get('_meta') or {}
    receipt = meta.pop('com.runeditrun/receipt', None)
    # A repeated id, a null and the numeric time next to its ISO label can all be inputs to the next call.
    value = result['structuredContent'] if plain else once(result)
    if plain and meta.get('com.runeditrun/untrusted') and not (isinstance(value, dict) and value.get('_notice')):
        say(row['name'] + ', untrusted', True)
    say(row['name'], value)
    if isinstance(receipt, dict):
        say(row['name'] + ', receipt', labels(receipt, ('id', 'decision_id', 'approval_id', 'standing_approval', 'yes')))
    if waiting:
        resolved = put_on_today(waiting, options, params, door, options.no_mail or row.get('no_mail') is True)
        return HELD if resolved else UNRESOLVED_HOLD
    return 1 if result.get('isError') else 0


if __name__ == '__main__':
    sys.exit(main())
