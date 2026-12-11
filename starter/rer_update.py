#!/usr/bin/env python3
"""Move the company's one rer (sandbox/rer) to the newer version its manager asked for in work/rer-update.

usage: python3 -I -B <harness>/starter/rer_update.py <starter settings> [--request-latest]

This runs outside the seal: the host and the starter run that rer, and it checks publishers' signed release notices, so no
pass may write it. A pass supplies only a version number. The package, its registry, npm's settings and cache are fixed here,
nothing of the package is run before npm has checked its registry signature, and only a newer version is installed. The
outcome goes to work/rer-update.result and the request is removed, whatever the outcome. The caller holds nothing: this
takes the pass lock itself and, while another holds it, leaves the request for later.
--request-latest checks whether the installed launcher can take tool releases and requests the settled version if needed.
"""
import argparse
import json, os, re, shutil, signal, stat, subprocess, sys, tempfile, time

PACKAGE = '@runeditrun/rer'
REGISTRY = 'https://registry.npmjs.org/'
VERSION = re.compile(r'[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}')
REQUEST, RESULT = 'rer-update', 'rer-update.result'
RETRY_SECONDS = 300


class Refused(Exception):
    pass


def parts(version):
    return tuple(int(part) for part in version.split('.'))


def installed(folder):
    with open(os.path.join(folder, 'node_modules', *PACKAGE.split('/'), 'package.json')) as manifest:
        return json.load(manifest)['version']


def asked(work):
    """The version a pass wrote, or None without a request. Every file step goes through the work folder's descriptor."""
    try:
        fd = os.open(REQUEST, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=work)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as request:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refused('the request is not a plain file')
        text = request.read(64).decode('ascii', 'replace').strip()
    if not VERSION.fullmatch(text):
        raise Refused('write only the version number, such as 1.2.3')
    return text


def request_latest(config):
    folder = config['folder']
    current = installed(os.path.join(folder, 'sandbox', 'rer'))
    env = {'npm_config_registry': REGISTRY}
    done = subprocess.run([config['node'], config['rer'], '--version'], cwd=folder, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=True)
    if not VERSION.fullmatch(current) or done.stdout.strip() != current:
        raise Refused('the company launcher does not answer with its installed version')
    latest = os.path.join(os.path.dirname(config['rer']), 'update', 'latest.mjs')
    done = subprocess.run([config['node'], latest], cwd=folder, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=True)
    version = done.stdout.strip()
    if not VERSION.fullmatch(version):
        raise Refused('npm did not report a settled stable rer release')
    if parts(version) <= parts(current):
        return True
    work = os.path.join(folder, 'work')
    os.makedirs(work, mode=0o700, exist_ok=True)
    # A sealed starter restarts to install. Throttle automatic retries across those restarts too.
    result = os.path.join(work, RESULT)
    try:
        with os.fdopen(os.open(result, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as previous:
            info = os.fstat(previous.fileno())
            if (stat.S_ISREG(info.st_mode) and time.time() - info.st_mtime < RETRY_SECONDS
                    and b' refused: ' in previous.read(128)):
                return False
    except FileNotFoundError:
        pass
    try:
        with open(os.path.join(work, REQUEST), 'x') as output:
            output.write(version + '\n')
    except FileExistsError:
        pass
    return False


def install(node, version, stage):
    """A fresh install of exactly that release in `stage`, from the registry alone, with its signature checked."""
    project = os.path.join(stage, 'rer')
    os.mkdir(project)
    with open(os.path.join(project, 'package.json'), 'w') as manifest:
        manifest.write('{"private": true}\n')
    for name in ('user.npmrc', 'global.npmrc'):
        open(os.path.join(stage, name), 'w').close()
    tools = os.path.dirname(node)
    env = {'PATH': f'{tools}:/usr/bin:/bin', 'HOME': stage, 'npm_config_cache': os.path.join(stage, 'cache'),
           'npm_config_userconfig': os.path.join(stage, 'user.npmrc'), 'npm_config_globalconfig': os.path.join(stage, 'global.npmrc'),
           'npm_config_registry': REGISTRY, 'npm_config_update_notifier': 'false'}

    def npm(*args):
        done = subprocess.run([os.path.join(tools, 'npm'), *args, '--prefix', project], cwd=project, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600)
        if done.returncode:
            raise Refused(f'npm {args[0]} failed: ' + ' '.join((done.stderr or done.stdout).split())[-300:])

    npm('install', f'{PACKAGE}@{version}', '--ignore-scripts', '--no-audit', '--no-fund', '--loglevel=error')
    npm('audit', 'signatures')
    done = subprocess.run([node, os.path.join(project, 'node_modules', *PACKAGE.split('/'), 'global', 'rer.mjs'), '--version'],
                          cwd=project, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    if installed(project) != version or done.stdout.strip() != version:
        raise Refused(f'the installed package does not answer as {version}')
    return project


def update(config, version):
    folder = config['folder']
    target = os.path.join(folder, 'sandbox', 'rer')
    if config['rer'] != os.path.join(target, 'node_modules', *PACKAGE.split('/'), 'global', 'rer.mjs'):
        raise Refused('this company does not keep its rer in sandbox/rer')
    if os.path.realpath(target) != target:
        raise Refused('sandbox/rer must not pass through a link')
    current = installed(target)
    if parts(version) <= parts(current):
        raise Refused(f'the company already runs rer {current}; only a newer version is installed')
    stage = tempfile.mkdtemp(prefix='rer-update-')
    try:
        fresh = install(config['node'], version, stage)
        old = os.path.join(stage, 'previous')
        shutil.move(target, old)
        try:
            shutil.move(fresh, target)
        except BaseException:
            shutil.move(old, target)
            raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return f'installed rer {version} (was {current})'


def main(settings, latest=False):
    with open(settings) as file:
        config = json.load(file)
    if latest:
        try:
            return 0 if request_latest(config) else 78
        except (OSError, ValueError, TypeError, KeyError, Refused, subprocess.SubprocessError) as error:
            print(f'rer_update.py: launcher release check failed ({type(error).__name__})', file=sys.stderr)
            return 78
    folder = config['folder']
    try:
        work = os.open(os.path.join(folder, 'work'), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        os.stat(REQUEST, dir_fd=work, follow_symlinks=False)
    except FileNotFoundError:
        return
    lock = os.path.join(folder, 'passes', '.lock')
    os.makedirs(os.path.dirname(lock), mode=0o700, exist_ok=True)
    try:
        os.mkdir(lock)
    except FileExistsError:
        return
    try:
        try:
            outcome = update(config, asked(work))
        except Refused as refusal:
            outcome = f'refused: {refusal}'
        except Exception as error:  # one answer per request: a failure left in place would be tried at every start
            outcome = f'refused: {type(error).__name__}: {str(error)[:200]}'
        line = f'{time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())} {outcome}'
        try:
            os.unlink(RESULT, dir_fd=work)
        except FileNotFoundError:
            pass
        with os.fdopen(os.open(RESULT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=work), 'w') as result:
            result.write(line + '\n')
        os.unlink(REQUEST, dir_fd=work)
        print(f'rer_update.py: {line}', flush=True)
    finally:
        os.rmdir(lock)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # a stopped starter still frees the lock and restores the copy
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('settings')
    parser.add_argument('--request-latest', action='store_true')
    options = parser.parse_args()
    sys.exit(main(options.settings, options.request_latest))
