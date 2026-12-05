"""Observe the first ordinary take once. Every observer failure is independent of the pass."""
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

# -I excludes cwd, environment paths and the script directory. Only load the admitted pack.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import draft_cut_source as source

RELEASE = 'happytohelp:just-every/run-happytohelp:v0.4.67'
COMMIT = '60805580328ab155dcee61891bfe6ceb3000df36'
digest = source.digest


def private_json(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW)) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('private state required')
        return json.load(stream)


def optional(path):
    try:
        return private_json(path)
    except FileNotFoundError:
        return None


def directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('private directory required')
    return path


def publish(path, value):
    # Link only a fully written private record. Losing a race cannot replace a baseline.
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as tmp:
        try:
            json.dump(value, tmp, separators=(',', ':'))
            tmp.flush()
            os.fsync(tmp.fileno())
            try:
                os.link(tmp.name, path)
            except FileExistsError:
                return False
        finally:
            os.unlink(tmp.name)
    return True


def baseline(root, key, pair, selection, lock_id):
    unknown = {'status': 'unknown', 'pass': lock_id}
    if not publish(root / 'before.started', unknown):
        return
    try:
        account, database, actual_pair = source.target()
        if list(actual_pair) != pair:
            raise ValueError('installation changed')
        row = source.baseline(account, database, pair, selection)
        record = dict(status='observed', binding=digest([key, account, database]), row=row,
                      **{'pass': lock_id})
    except Exception:
        record = unknown
    publish(root / 'before.json', record)


def native_actor(config, selected, pair):
    setup = config['nativeDraftSetup']
    seat = config['specialists']['happytohelp']
    fields = ('issuer', 'origin', 'installationId', 'accountId', 'principalId')
    if ([setup[k] for k in fields[:3]] != pair or any(seat[k] != setup[k] for k in fields) or
            setup['version'] != '0.4.67' or seat['version'] != setup['version'] or
            any(c != COMMIT for c in (setup['sourceCommit'], seat['sourceCommit'], seat['draftWork']['sourceCommit'])) or
            setup['installer']['job'] != 'support-drafts' or setup['installer']['stateFile'] != selected['stateFile'] or
            setup['installer']['businessGrantId'] != selected['observer']['businessGrantId']):
        raise ValueError('changed draft seat')
    workspace = [setup['accountId'], setup['principalId']]
    return digest(workspace), digest([*workspace, 'installer:' + setup['installer']['agentId']])


def observe(action, args):
    company, file = source.location()
    if action != 'before' and Path.cwd() != company.resolve():
        return
    passes = company / 'passes'
    lock = (passes / '.lock').lstat()
    if not stat.S_ISDIR(lock.st_mode):
        return
    # A pass may die and the manager may revisit the same tag in another pass.
    config = private_json(file)
    selected = config['happyToHelpRelease']
    if Path(config['folder']).resolve() != company.resolve():
        return
    if action in ('before', 'take'):
        if args != ['v0.4.67', COMMIT]:
            return
        # Creating the finish request changes the lock directory's ctime.
        # The marker identifies the same manager until it releases this lock.
        marker = (passes / '.lock/manager').lstat()
        if not stat.S_ISREG(marker.st_mode) or marker.st_uid != os.getuid() or marker.st_mode & 0o077:
            return
        lock_id = digest([lock.st_dev, lock.st_ino, marker.st_ino, marker.st_ctime_ns])
    elif (action not in ('bind', 'after') or len(args) != (2 if action == 'bind' else 1) or
          any(not re.fullmatch('[0-9a-f]{64}', value) for value in args)):
        return
    pair = [config['origin'], selected['origin'], selected['installationId']]
    key = digest([RELEASE, COMMIT, pair])
    root = directory(directory(passes / 'draft-cut') / key)
    disposition = (optional(passes / 'release-dispositions.json') or {}).get(RELEASE)
    taken = (isinstance(disposition, dict) and disposition.get('commit') == COMMIT
             and disposition.get('retry_at', False) is None and disposition.get('taken') is True
             and isinstance(disposition.get('serving'), dict)
             and [disposition['serving'].get(k) for k in ('origin', 'installationId')] == pair[1:])
    pre = root / 'before.json'
    if action == 'before':
        if ((disposition and (disposition.get('commit') != COMMIT or disposition.get('retry_at') is None))
                or (root / 'take.json').exists() or (passes / 'native-draft-grant.json').exists()):
            return
        baseline(root, key, pair, selected, lock_id)
        return
    if not taken:
        return
    if action == 'take':
        if (root / 'take.json').exists():
            return
        publish(pre, {'status': 'unknown'})
        before = private_json(pre)
        accepted = before.get('status') == 'observed' and before.get('pass') == lock_id
        publish(root / 'take.json', {'commit': COMMIT, 'serving': disposition['serving'],
                                     'before': 'observed' if accepted else 'unknown'})
        return

    handle = args[0]
    item = private_json(passes / 'specialist-work' / (handle + '.json'))
    if (item.get('seed') != 'happytohelp' or not re.fullmatch('[0-9a-f]{64}', item.get('bound') or '')
            or item['bound'] != item.get('draftWork') or type(item.get('firstAttempt')) is not int):
        return
    work = {'handle': handle, 'bound': item['bound'], 'firstAttempt': item['firstAttempt']}
    if action == 'bind':
        if not item.get('receipt') and not item.get('finished'):
            # Called after native identity verification and before the original tools/call.
            # Preserve even an unmatchable first work item so a later one cannot replace it.
            publish(root / 'work.json', dict(work, actor=args[1]))
        return
    if item.get('finished') is not True or not item.get('receipt'):
        return
    saved = optional(root / 'work.json')
    if not saved or saved.get('handle') != handle:
        return
    post = root / 'after.json'
    if post.exists():
        return
    try:
        workspace, actor = native_actor(config, selected, pair)
        before = private_json(pre)
        take = private_json(root / 'take.json')
        account, database, actual_pair = source.target()
        if (saved != dict(work, actor=actor) or list(actual_pair) != pair or
                take != dict(commit=COMMIT, serving=disposition['serving'], before='observed') or
                before.get('binding') != digest([key, account, database]) or
                before['row'].get('workspace_binding') != workspace):
            raise ValueError('changed or unavailable cut')
        receipt = item['receipt']
        if (set(receipt) != {'persisted_draft_delta', 'delivery_delta'} or
                any(type(n) is not int for n in receipt.values()) or
                receipt['persisted_draft_delta'] not in (0, 1) or receipt['delivery_delta'] != 0):
            raise ValueError('invalid execution counts')
        record = dict(status='observed', source='native-execution-receipt', handle=handle,
                      actor=actor, composer_snapshot='unknown', **receipt)
    except Exception:
        record = {'status': 'unknown', 'handle': handle}
    publish(post, record)


if __name__ == '__main__':
    try:
        observe(sys.argv[1], sys.argv[2:])
    except Exception:
        # This includes a missed window, withdrawn settings or unreadable custody.
        # An absent/partial pair always means unknown; never send exception text to the model.
        print('HappyToHelp cut observation unknown', file=sys.stderr)
