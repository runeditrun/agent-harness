"""Use the selected package in the desktop install without moving the helper's pin."""
import json
import os
import re
import subprocess

PACKAGE = '@runeditrun/rer'
RELEASE = re.compile(r'versions/([0-9][a-zA-Z0-9.-]*)-[a-f0-9]{8}')
ENTRY = 'global/rer.mjs'


class Refused(Exception):
    pass


def release(root, selected):
    match = RELEASE.fullmatch(selected)
    package = os.path.join(root, selected)
    entry = os.path.join(package, ENTRY)
    manifest = os.path.join(package, 'package.json')
    if not match or os.path.realpath(entry) != entry or os.path.realpath(manifest) != manifest:
        raise Refused('the desktop rer package must be an installed version within the company')
    if not os.path.isfile(entry):
        raise Refused('the desktop rer entrypoint is missing')
    with open(manifest) as source:
        data = json.load(source)
    if data.get('name') != PACKAGE or data.get('version') != match[1]:
        raise Refused('the desktop rer package does not match its install directory')
    return match[1]


def layout(config):
    root = os.path.join(config['folder'], '.rer-home', 'data', 'rer')
    pin = os.path.relpath(os.path.dirname(os.path.dirname(config['rer'])), root)
    if config['rer'] != os.path.join(root, pin, ENTRY):
        raise Refused('the desktop helper needs its installed rer pin')
    release(root, pin)
    selected = os.readlink(os.path.join(root, 'current'))
    return root, pin, selected, release(root, selected)


def activate(config, stage, package, version, before, check):
    root, pin, prior, current = before
    # Use the signed package's ordinary installer to build the digest-named version in isolation.
    # Pruning there cannot remove the package the OS service is still pinned to.
    data = os.path.join(stage, 'data')
    launcher_env = {'HOME': stage, 'RER_HOME': os.path.join(stage, 'rer-home'), 'XDG_DATA_HOME': data,
                    'XDG_BIN_HOME': os.path.join(stage, 'bin'),
                    'PATH': f'{os.path.dirname(config["node"])}:/usr/bin:/bin', 'RER_INSTALL_NO_NEXT': '1'}
    subprocess.run([config['node'], os.path.join(package, ENTRY), 'cli', 'install'], cwd=stage,
                   env=launcher_env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=True)
    staging = os.path.join(data, 'rer')
    selected = os.readlink(os.path.join(staging, 'current'))
    if release(staging, selected) != version or selected in (prior, pin):
        raise Refused('the staged desktop rer does not match the requested release')
    if layout(config) != before:
        raise Refused('the desktop rer installation changed during the update')

    active = os.path.join(root, 'current')
    target = os.path.join(root, selected)
    new_link, old_link = os.path.join(stage, 'next'), os.path.join(stage, 'previous')
    record_path, next_record = os.path.join(root, 'install.json'), os.path.join(stage, 'install.json')
    with open(record_path) as source:
        record = json.load(source)
    with open(next_record, 'x') as output:
        json.dump({**record, 'previous': os.path.basename(prior)}, output)
        output.write('\n')
    os.symlink(selected, new_link)
    os.symlink(prior, old_link)
    # An inactive version can be left by an interrupted update. Replace it from the verified stage.
    if os.path.lexists(target):
        os.rename(target, os.path.join(stage, 'inactive'))
    os.rename(os.path.join(staging, selected), target)
    try:
        os.replace(new_link, active)
        check(os.path.join(active, ENTRY), version)
        os.replace(next_record, record_path)
    except BaseException:
        if os.readlink(active) == selected:
            os.replace(old_link, active)
        raise
    return f'installed rer {version} (was {current})'
