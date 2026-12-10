#!/usr/bin/env python3
"""Run the Business starter inside the company's seal (macOS). README.md, "Sealed start".

usage: /usr/bin/python3 -I <harness>/starter/seal.py <starter settings>

The company's user service runs this in place of `node <harness>/starter/main.mjs <settings>`. It runs outside the seal,
checks the settings and every path they name, fills seal.sb for this company and replaces itself with sandbox-exec running
main.mjs under that profile, with a fixed environment. The starter, each setup session, pass and specialist, and everything
they start inherit the seal. The settings are the starter's own (README.md), plus an optional "seal": {"ports": "<low>-<high>", "loopback": true}:
the company's loopback ports, the only ones its processes may connect to on this computer, and the only ports they may listen on;
and loopback, for a company whose builds start a server on a port the kernel picks (Miniflare's build-time render does), which
opens this computer's own addresses for connecting and listening, every port, and nothing else.
"""
import fcntl, hashlib, json, os, pwd, re, stat, subprocess, sys

HERE = os.path.dirname(os.path.realpath(__file__))
HARNESS = os.path.dirname(HERE)
SAFE = re.compile(r'^/[A-Za-z0-9._/ +@-]*$')  # every path goes into a profile string literal
# The agent's home: only its managed policy files open (README.md, "Sealed start"). Claude signs in through the keychain;
# its account file (the account's address, every project the home has run) and the rest of the home stay closed.
AGENT_FILES = ('policy-limits.json', 'policy-limits.json.signature.json', 'policy-limits.json.stamp.json',
               'remote-settings.json', 'remote-settings.json.signature.json', 'remote-settings.json.synced-at')
# A build's server (Miniflare's, started for the render) listens on a port the kernel picks and connects to it, so it needs
# listening and connecting on every loopback port. The sandbox cannot filter a port range, port 0 or one address; `localhost`
# names this computer's own addresses for connecting, and for listening it names every address (measured, README.md).
LOOPBACK_RULES = '''(allow network-outbound (remote ip "localhost:*"))
(allow network-bind (local ip "localhost:*"))'''
SSH = 'ssh -F /dev/null -o IdentitiesOnly=yes -o IdentityFile=/dev/null'


def refuse(why):
    print(f'seal.py: refused: {why}', file=sys.stderr, flush=True)
    sys.exit(2)


def safe(path, what):
    if not isinstance(path, str) or not SAFE.match(path) or os.path.normpath(path) != path:
        refuse(f'{what} must be a plain absolute path')
    return path


def private(path, what, kind=stat.S_ISDIR, info=None):
    info = info or os.lstat(path)
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        refuse(f'{what} must be a private {"folder" if kind is stat.S_ISDIR else "file"} owned by this user')


# The scaffold is made outside the seal in folders a sealed process can change, and a process of the previous seal may still
# run (children are detached): every step goes through a folder descriptor opened without following a symlink, so a folder
# swapped for a link makes the start refuse instead of creating anything outside the company.
def private_dir(name, parent):
    try:
        os.mkdir(name, 0o700, dir_fd=parent)
    except FileExistsError:
        pass
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    private(name, name, info=os.fstat(fd))
    return fd


def private_file(name, parent):
    fd = os.open(name, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
    try:
        private(name, name, stat.S_ISREG, os.fstat(fd))
    finally:
        os.close(fd)


def point_link(target, name, parent):
    """Points the link <name> in the folder <parent> at <target>, replacing whatever is there."""
    try:
        os.unlink(name + '.new', dir_fd=parent)
    except FileNotFoundError:
        pass
    os.symlink(target, name + '.new', dir_fd=parent)
    os.replace(name + '.new', name, src_dir_fd=parent, dst_dir_fd=parent)


def one_name(top):
    """A file the seal fixes must have no second name: a hard link made before the seal (in a folder the company could write,
    such as a harness's staging folder) would stay writable from inside, since the seal's rules are by path."""
    stack = [top]
    while stack:
        path = stack.pop()
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(info.st_mode):
            stack += [os.path.join(path, name) for name in os.listdir(path)]
        elif info.st_nlink != 1:
            refuse(f'{path} has another name (a hard link), so the seal cannot fix it; reinstall it')


def inside(path, folder):
    return path.startswith(folder + '/')


def esc(path):
    return re.sub(r'([.\[\](){}*+?^$|\\])', r'\\\1', path)


def resolve(path, homes):
    """The symlinks met on the way to an executable (literals) and the folder its versions live in (subpath)."""
    links, parts, current = [], path.strip('/').split('/'), '/'
    for _ in range(40):
        if not parts:
            break
        current = os.path.join(current, parts.pop(0))
        if os.path.islink(current):
            links.append(current)
            target = os.readlink(current)
            target = os.path.normpath(target if target.startswith('/') else os.path.join(os.path.dirname(current), target))
            parts, current = target.strip('/').split('/') + parts, '/'
    real = os.path.realpath(path)
    root = os.path.dirname(real)
    if os.path.basename(root) == 'bin':  # <versions>/<runtime>/bin/<exe>: every runtime of that kind, so an update keeps working
        root = os.path.dirname(os.path.dirname(root))
    return ([link for link in links if any(inside(link, home) for home in homes)],
            root if any(inside(root, home) for home in homes) else None)


def program_reads(path, home, account, folder):
    """What the seal opens (read only) for a program: nothing more inside the company or harness; else its links and versions."""
    real = os.path.realpath(path)
    if inside(real, folder) or inside(real, HARNESS):
        return [], None
    links, root = resolve(path, (home, account))
    if root and any(root == p or inside(p, root) for p in (home, account, folder)):
        refuse(f'{path} lives in a folder that holds the home or the company ({root}); install it in its own folder')
    return links, root


def parents(path):
    out, p = [], os.path.dirname(path)
    while p not in ('/', ''):
        out.append(p)
        p = os.path.dirname(p)
    return out


def connections(config, env, folder, home):
    """What the seal opens for the agent connections, checked from the settings (which nothing inside writes) before
    anything is made outside the seal: one executable per kind, each Claude home (the sign-in home's or the company's),
    and each Codex connection's folder in .seal with the one sign-in file its `auth` names."""
    agents = config.get('agent')
    pool = isinstance(agents, list)
    if not pool:
        agents = [agents]
    if not agents or any(not isinstance(a, dict) or a.get('kind') not in ('claude', 'codex') for a in agents):
        refuse('the sealed start requires Claude Code or Codex connections')
    if not pool and agents[0]['kind'] != 'claude':
        refuse('a Codex connection belongs in a list of connections')
    binaries, claude_homes, codex = {}, [], []
    for agent in agents:
        kind, binary = agent['kind'], agent.get('bin')
        if binary is None and os.path.basename(binaries.get(kind, '')) == kind:
            binary = binaries[kind]
        binary = safe(binary, 'agent.bin')
        if binaries.setdefault(kind, binary) != binary:
            refuse(f'all sealed {kind} connections must use the same executable')
        if pool and (not isinstance(agent.get('model'), str) or not agent['model'].strip()):
            refuse('each sealed agent connection must name a model')
        if kind == 'codex':
            codex.append(codex_connection(agent, folder, home))
            continue
        path = safe(agent.get('home') if pool else env.get('CLAUDE_CONFIG_DIR') or agent.get('home'), 'the sealed Claude home')
        if not (inside(path, home) or pool and inside(path, folder)):
            refuse('a sealed Claude home must be a Claude folder in the sign-in home or the company')
        if os.path.realpath(path) != path or not os.path.isdir(path):
            refuse('a sealed Claude home must be an existing folder without symlinks')
        claude_homes.append(path)
    return binaries, list(dict.fromkeys(claude_homes)), codex


def codex_connection(agent, folder, home):
    """Codex writes its sessions and state in its home, so that is the company's own .seal/codex-<name>; only the host's
    sign-in file is linked into it. Codex follows the link and replaces that file when it renews its sign-in."""
    path = safe(agent.get('home'), 'agent.home')
    if os.path.dirname(path) != os.path.join(folder, '.seal') or not re.fullmatch(r'codex-[A-Za-z0-9_-]+', os.path.basename(path)):
        refuse('a sealed Codex home is <company>/.seal/codex-<name>')
    auth = safe(agent.get('auth'), 'agent.auth')
    if os.path.basename(auth) != 'auth.json' or not inside(auth, home) or inside(auth, folder) or os.path.realpath(auth) != auth:
        refuse('agent.auth must name an auth.json in the sign-in home, outside the company and without symlinks')
    info = os.lstat(auth)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
        refuse('agent.auth must be a file of this user\'s with one name')
    return path, auth


def main(argv):
    if sys.platform != 'darwin':
        refuse('the sealed start runs on macOS (sandbox-exec)')
    if len(argv) != 1:
        refuse('usage: seal.py <starter settings>')
    account, user = pwd.getpwuid(os.getuid()).pw_dir, pwd.getpwuid(os.getuid()).pw_name
    settings = safe(os.path.abspath(argv[0]), 'the settings')
    private(settings, 'the settings', stat.S_ISREG)
    config = json.load(open(settings))
    folder = safe(config.get('folder'), 'folder')
    if os.path.realpath(folder) != folder:
        refuse('folder must not pass through a symlink')
    # Claude names the conversation folder by the path with every other character as '-': a_b and a-b would share one.
    if not re.fullmatch(r'[A-Za-z0-9-]+', os.path.basename(folder)):
        refuse('the company folder\'s name must use only letters, digits and -')
    private(folder, 'the company folder')
    if not inside(settings, folder) or os.path.realpath(settings) != settings:
        refuse('the settings must be a file inside the company folder')
    harness = safe(config.get('harness'), 'harness')
    if os.path.realpath(harness) != HARNESS:
        refuse('the settings must name the harness this seal.py belongs to')
    env = config.get('env') or {}
    home = safe(env.get('HOME'), 'env.HOME')  # the home the agent signs in under; the account's own home is closed too
    if os.path.realpath(home) != home or not os.path.isdir(home) or os.lstat(home).st_uid != os.getuid():
        refuse('env.HOME must be a folder this user owns')
    binaries, claude_homes, codex = connections(config, env, folder, home)
    if not inside(folder, home) and not inside(folder, account):
        refuse('the company folder must be inside this user\'s home')
    if any(p == HARNESS or inside(p, HARNESS) for p in (folder, home, account)):
        refuse('the harness must not hold the company folder or the home')
    keychains = os.path.realpath(os.path.join(account, 'Library', 'Keychains'))
    node, rer = safe(config.get('node'), 'node'), safe(config.get('rer'), 'rer')
    for path in (node, *binaries.values()):
        if not os.access(path, os.X_OK):
            refuse(f'{path} is not executable')
    if not inside(os.path.realpath(rer), folder) and not inside(os.path.realpath(rer), HARNESS):
        refuse('rer must be the company\'s own')
    ports = (config.get('seal') or {}).get('ports')
    loopback = (config.get('seal') or {}).get('loopback', False)
    if not isinstance(loopback, bool):
        refuse('seal.loopback is true or false')
    port_rules = []
    if ports is not None:
        m = re.fullmatch(r'([0-9]{4,5})-([0-9]{4,5})', str(ports))
        if not m or not 1024 <= int(m[1]) <= int(m[2]) <= 65535 or int(m[2]) - int(m[1]) >= 1000:
            refuse('seal.ports is <low>-<high>, at most 1000 ports above 1023')
        own = range(int(m[1]), int(m[2]) + 1)
        port_rules = [f'(allow network-outbound (remote ip "localhost:{p}"))' for p in own]
        # A bind rule names a port only, never an address: listening on the own ports is allowed on every interface.
        port_rules.append('(allow network-bind\n  ' + '\n  '.join(f'(local ip "*:{p}")' for p in own) + ')')

    # The company's seal scaffold, made outside the seal: config files that keep the owner's logins out of default reach.
    scaffold, sealed_bin = os.path.join(folder, '.seal'), os.path.join(folder, '.seal', 'bin')
    company = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    private(folder, 'the company folder', info=os.fstat(company))
    seal_fd = private_dir('.seal', company)
    for name in ('xdg', 'azure'):
        os.close(private_dir(name, seal_fd))
    for name in ('gitconfig', 'npmrc'):
        private_file(name, seal_fd)
    # The company's temp folder, its TMPDIR, is ~/.rer-seal/<8 hex>: in this user's own home, never in the shared /private/tmp,
    # which clean-ups and the system's sweep empty. Sockets need a short path (sun_path holds 104 bytes, its NUL included):
    # rer's job supervisor socket name is 60 bytes and Chromium's singleton socket 54, so the folder stays under 43 bytes,
    # and the company folder (~/.orchestrator/companies/setup-<8 hex>, 51 bytes) cannot hold it. main.mjs makes it again
    # before each turn if it goes, and ends for the service to start it here when its parent went too.
    account_fd = os.open(os.path.realpath(account), os.O_RDONLY | os.O_DIRECTORY)
    seals_fd = private_dir('.rer-seal', account_fd)
    leaf = hashlib.sha256(folder.encode()).hexdigest()[:8]
    os.close(private_dir(leaf, seals_fd))
    os.close(seals_fd)
    os.close(account_fd)
    tmp = safe(os.path.join(os.path.realpath(account), '.rer-seal', leaf), 'the temp folder')
    try:  # main.mjs links it at its first start; inside the seal the link is fixed
        os.stat('pack', dir_fd=company, follow_symlinks=False)
    except FileNotFoundError:
        os.symlink(os.path.relpath(HARNESS, folder), 'pack', dir_fd=company)
    # The agent's program reaches PATH through a link in the company, not through its own folder: that folder (such as
    # ~/.local/bin) often holds other programs the seal closes, and a program found by name there (execvp) stops at it.
    bin_fd = private_dir('bin', seal_fd)
    for binary in binaries.values():
        point_link(binary, os.path.basename(binary), bin_fd)
    point_link(os.path.join(HERE, 'bin', 'mktemp'), 'mktemp', bin_fd)
    # The children's HOME: the company's own, so the tools that keep files in ~ (npm's cache, wrangler, gh and the rest)
    # work and keep them in the company. Its Library/Keychains is a link to this user's keychain folder, the one place the
    # agent's sign-in is found by (the Security framework looks in $HOME/Library/Keychains).
    home_fd = private_dir('home', seal_fd)
    library_fd = private_dir('Library', home_fd)
    point_link(keychains, 'Keychains', library_fd)
    for path, auth in codex:
        codex_fd = private_dir(os.path.basename(path), seal_fd)
        point_link(auth, 'auth.json', codex_fd)
        os.close(codex_fd)
    for fd in (library_fd, home_fd, bin_fd, seal_fd, company):
        os.close(fd)

    reads, opened = [], [folder, tmp, keychains]
    for link in {os.path.join(home, 'Library', 'Keychains'), os.path.join(account, 'Library', 'Keychains')} - {keychains}:
        if os.path.islink(link):
            reads.append(f'(literal "{link}")')
    for path in (node, *binaries.values()):
        links, root = program_reads(path, home, account, folder)
        reads += [f'(literal "{link}")' for link in links]
        if root:
            reads.append(f'(subpath "{safe(root, root)}")')
            opened.append(root)
    if not inside(HARNESS, folder):
        reads.append(f'(subpath "{safe(HARNESS, "the harness")}")')
        opened.append(HARNESS)
    slug = re.sub(r'[^A-Za-z0-9]', '-', folder)
    agent_read = [f'(literal "{os.path.join(claude, n)}")' for claude in claude_homes for n in AGENT_FILES]
    projects = [os.path.join(claude, 'projects', slug) for claude in claude_homes]
    # Claude renews its sign-in (it lasts hours) only while it holds its lock folders in that home; the new sign-in goes
    # to the keychain.
    renewals = [rule for claude in claude_homes for rule in (
        f'(regex #"^{esc(claude)}/\\.(oauth_refresh|storage-write)\\.lock(\\..*)?$")', f'(literal "{claude}.lock")')]
    opened += projects
    # The sign-in file in the host's Codex home, the lock Codex holds to renew it and the temporary file it renames over
    # it; nothing else of that home.
    sign_ins = [rule for _, auth in codex for rule in (
        f'(literal "{auth}")', f'(literal "{auth}.lock")', f'(regex #"^{esc(os.path.dirname(auth))}/\\.auth-[A-Za-z0-9]+$")')]
    def reachable(entry):  # a PATH folder the seal keeps open: outside both homes, or inside what is opened above
        real = os.path.realpath(entry)
        return not any(real == h or inside(real, h) for h in (home, account)) or any(real == o or inside(real, o) for o in opened)
    child_path = ':'.join(dict.fromkeys([sealed_bin, *(e for e in str(env.get('PATH') or '').split(':') if e.startswith('/') and reachable(e)),
                                         os.path.dirname(node), '/usr/bin', '/bin', '/usr/sbin', '/sbin']))
    stat_only = {p for o in [*opened, *(auth for _, auth in codex)] for p in parents(o)}
    stat_only |= {p for claude in claude_homes for p in (claude, os.path.join(claude, 'projects'))}
    for fd in (0, 1, 2):  # the service's own stdio files: Node stops at start when it cannot stat one (writes go through the open file)
        try:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                stat_only.add(safe(fcntl.fcntl(fd, 50, bytes(1024)).split(b'\0', 1)[0].decode(), 'a stdio file'))  # F_GETPATH
        except OSError:
            pass
    stat_only = sorted(stat_only)
    settings_dir = os.path.dirname(settings)
    fixed = sorted({p for target in (settings_dir, HARNESS, os.path.join(folder, 'sandbox', 'rer'), os.path.join(folder, 'launch'))
                    if inside(target, folder) for p in [target, *parents(target)] if inside(p, folder)})
    for target in (settings, os.path.join(settings_dir, 'starter-service.json'), HARNESS, os.path.join(folder, 'sandbox', 'rer'),
                   os.path.join(folder, 'launch'), os.path.join(folder, 'ENV.sh'), os.path.join(folder, 'handover.json')):
        if inside(target, folder):
            one_name(target)
    values = {
        '@HOME@': home, '@HOME_RE@': esc(home), '@ACCOUNT@': safe(account, 'the account home'), '@ACCOUNT_RE@': esc(account),
        '@KEYCHAINS@': safe(keychains, keychains), '@C@': folder, '@C_RE@': esc(folder), '@TMP@': tmp, '@TMP_RE@': esc(tmp),
        '@PORTS@': '\n'.join(port_rules) or '; (no loopback ports: the settings name none)',
        '@LOOPBACK@': LOOPBACK_RULES if loopback else '; (loopback closed: seal.loopback is not set)',
        '@READ@': '\n  '.join(reads) or '(literal "/dev/null")',
        '@PARENTS@': '\n  '.join(f'(literal "{safe(p, p)}")' for p in stat_only),
        '@AGENT_READ@': '\n  '.join(agent_read) or '(literal "/dev/null")',
        '@PROJECTS@': '\n  '.join([*(f'(subpath "{p}")' for p in projects), *renewals]) or '(literal "/dev/null")',
        '@SIGN_INS@': '\n  '.join(sign_ins) or '(literal "/dev/null")',
        '@SETTINGS@': settings, '@SETTINGS_DIR@': settings_dir, '@HARNESS@': HARNESS,
        '@FIXED@': '\n  '.join(f'(literal "{p}")' for p in fixed) or '(literal "/dev/null")',
    }
    profile = open(os.path.join(HERE, 'seal.sb')).read()
    for key in sorted(values, key=len, reverse=True):
        profile = profile.replace(key, values[key])
    left = re.findall(r'@[A-Z_]+@', re.sub(r'(?m)^\s*;.*$', '', profile))
    if left:
        refuse('profile placeholders left unfilled: ' + ' '.join(sorted(set(left))))

    # Pool entries pass their own model to Claude. Only the legacy connection needs the model from its closed settings.
    model = None
    if isinstance(config['agent'], dict):
        try:
            model = json.load(open(os.path.join(claude_homes[0], 'settings.json'))).get('model')
        except (OSError, ValueError, AttributeError):
            pass
    # main.mjs passes these to every child over its settings' env (processes.mjs), so no child reads the owner's logins.
    sealed_env = {
        'HOME': os.path.join(scaffold, 'home'), 'USER': user, 'LOGNAME': user, 'SHELL': '/bin/bash', 'LANG': 'en_US.UTF-8',
        'PATH': child_path, 'STARTER_SEALED': '1',
        'TMPDIR': tmp + '/', 'CLAUDE_CODE_TMPDIR': tmp, 'MAC_CHROMIUM_TMPDIR': tmp,
        'TMPPREFIX': os.path.join(tmp, 'zsh'),  # zsh's here-document files, /tmp/zsh by default (shared /tmp is closed)
        'XDG_CONFIG_HOME': os.path.join(scaffold, 'xdg'), 'NPM_CONFIG_USERCONFIG': os.path.join(scaffold, 'npmrc'),
        'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.path.join(scaffold, 'gitconfig'), 'GIT_TERMINAL_PROMPT': '0',
        'GIT_SSH_COMMAND': SSH, 'AWS_CONFIG_FILE': '/dev/null', 'AWS_SHARED_CREDENTIALS_FILE': '/dev/null',
        'AZURE_CONFIG_DIR': os.path.join(scaffold, 'azure'),
    }
    if isinstance(model, str) and re.fullmatch(r'[A-Za-z0-9.\[\]_-]{1,80}', model):
        sealed_env['ANTHROPIC_MODEL'] = model
    # Still outside the seal: apply a newer rer the manager asked for (rer_update.py). A failure never stops the start.
    subprocess.run([sys.executable, '-I', '-B', os.path.join(HERE, 'rer_update.py'), settings], stdin=subprocess.DEVNULL)
    os.chdir(folder)
    os.execve('/usr/bin/sandbox-exec', ['sandbox-exec', '-p', profile, node, os.path.join(HERE, 'main.mjs'), settings], sealed_env)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, KeyError, TypeError) as error:
        refuse(f'{type(error).__name__}: {str(error)[:300]}')
