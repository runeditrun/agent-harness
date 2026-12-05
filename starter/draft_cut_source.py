"""Private ChargeDesk adapter. Only the already-granted deploy child can read D1."""
import hashlib
import json
import urllib.request
import os
from pathlib import Path
from types import SimpleNamespace

WITNESS = Path('/Users/zemaj/www/rer-consolidation/work/bz-hth-first-draft-witness-1')
PINS = {
    'witness.py': '795c5ad42468fad1b80a6c02b306fa95b897aac50add4fa7871ef03148cc484b',
    'snapshot.sql': '8b0ace197b81f80b62f8c9b93a9bc2ef1b02c5c0d9ce4843f841804c3a487a25',
    'execution.sql': '4c60e5bb536d6f9c8f92f90f4bd0d8d0a937ddb68f918889aa734330abb2c168',
}

# A provider error or changed wire projection must never become an observation file.
SNAPSHOT_FIELDS = frozenset('''
utc_ms linked_workspaces audit_watermark composer_slots prepared_slots prepare_operations
installation_prepare_operations operation_watermark email_rows mailbox_send_rows managed_mail_rows
mailbox_routing_rows integration_rows integration_attempts channel_rows message_rows message_watermark
mail_command_watermark chat_outbox_rows policy_revision policy_sequence policy_expiry_seconds local_pause
business_pause settings_stop receiver_matches confirmed_document_matches confirmed_digest_seen
'''.split())


def location():
    company = Path('/Users/zemaj/.orchestrator/companies/setup-9ef6565d')
    return company, company / 'creds/rer-business/starter.json'


def fixed_witness():
    content = {}
    for name, digest in PINS.items():
        raw = (WITNESS / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('witness changed')
        content[name] = raw.decode()
    namespace = {'__file__': str(WITNESS / 'witness.py'), '__name__': 'fixed_cut_witness'}
    exec(compile(content['witness.py'], namespace['__file__'], 'exec'), namespace)
    # Execute exactly the verified bytes, including when the source pack moves mid-pass.
    namespace['sql'] = lambda after: content['snapshot.sql'] + (
        content['execution.sql'] if after else ' SELECT * FROM snapshot')
    return SimpleNamespace(**namespace)


def target():
    return fixed_witness().target()


CARRIER = '741a2405258f5291a353f9c2831a9f872b8dee72'
PREDECESSOR_VERSION = '6cf147b5-a875-49a1-92f1-ef2d3dbfb1d0'
PROJECTION = (' SELECT snapshot.*, (SELECT project_id FROM link) AS workspace,'
              ' (SELECT owner_user_id FROM link) AS sponsor FROM snapshot')


def read_snapshot(account, database, statement, params):
    # The only caller supplies the fixed baseline SELECT. Keep native IDs in memory.
    witness = fixed_witness()
    url = f'https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query'
    request = urllib.request.Request(url, data=json.dumps({'sql': statement, 'params': params}).encode(),
        headers={'Authorization': 'Bearer ' + os.environ['CLOUDFLARE_API_TOKEN'],
                 'Content-Type': 'application/json'})
    with urllib.request.build_opener(witness.NoRedirect()).open(request, timeout=45) as response:
        body = json.load(response)
    if body.get('success') is not True or len(body['result']) != 1:
        raise ValueError('baseline unavailable')
    page = body['result'][0]
    if (page.get('success') is not True or len(page['results']) != 1 or
            page['meta'].get('changes', 0) != 0 or page['meta'].get('rows_written', 0) != 0):
        raise ValueError('expected one read-only snapshot')
    return page['results'][0]


def digest(values):
    return hashlib.sha256(json.dumps(values, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def baseline(account, database, pair, selection):
    witness = fixed_witness()
    if (os.environ.get('CLOUDFLARE_ACCOUNT_ID') != account or
            not selection['observer']['businessGrantId'] or
            os.environ.get('RER_BUSINESS_GRANT') != selection['observer']['businessGrantId'] or
            Path(selection['stateFile']) != witness.DEPLOY ):
        raise PermissionError('deploy child mismatch')

    receipt = witness.read(witness.DEPLOY)['receipt']
    if receipt['source']['sha'] != CARRIER or receipt['provider']['versionId'] != PREDECESSOR_VERSION:
        raise ValueError('predecessor deployment changed')

    def query(statement, params):
        if statement != witness.sql(False) or len(params) != 4:
            raise ValueError('expected baseline')
        statement = statement.removesuffix(' SELECT * FROM snapshot') + PROJECTION
        row = read_snapshot(account, database, statement, params)
        if row.keys() != SNAPSHOT_FIELDS | {'workspace', 'sponsor'}:
            raise ValueError('unexpected baseline projection')
        workspace, sponsor = row.pop('workspace'), row.pop('sponsor')
        if (not all(isinstance(v, str) and v for v in (workspace, sponsor)) or
                any(v is not None and type(v) is not int for v in row.values()) or
                row['linked_workspaces'] != 1 or row['receiver_matches'] != 1):
            raise ValueError('ambiguous workspace or receiver')
        row['workspace_binding'] = digest([workspace, sponsor])
        return row

    return witness.observation(query, pair)
