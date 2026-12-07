"""Run a Business call whose answer carries a secret, keep the secret out of the transcript.

python3 -I pack/skills/set-up/secret-to-file.py --env-file <tool env file> -- rer business call mail.sender --tool T --address URL

The call's own stdout is captured, never shown. Its answer's `settings` and `secret` values are written into the env
file (an owned 0600 file, created if absent; other lines kept), and the answer is printed with each secret value
replaced by where it went. Anything else the call writes is shown only with every secret value masked. The env file is
checked before the call, because a call such as mail.sender replaces the tool's key the moment it answers.
"""
import json
import os
import re
import stat
import subprocess
import sys

NAME = re.compile(r"[A-Z][A-Z0-9_]*")


def refuse(words, code=2):
    sys.stderr.write(f"secret-to-file: {words}\n")
    sys.exit(code)


def arguments(argv):
    if len(argv) < 4 or argv[0] != "--env-file" or argv[2] != "--":
        refuse("usage: secret-to-file.py --env-file FILE -- rer business call TOOL [--flag VALUE ...]")
    return os.path.abspath(argv[1]), argv[3:]


def existing(path):
    """The env file's lines, or None when it does not exist yet; refuses one rer deploy would refuse."""
    if not os.path.isdir(os.path.dirname(path)):
        refuse(f"no folder for {path}; nothing was called")
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        refuse(f"{path} is not an owned private regular file (0600); nothing was called")
    with open(path, encoding="utf-8") as handle:
        return handle.read().splitlines()


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def writable(name, value):
    return isinstance(value, str) and NAME.fullmatch(name) and "\n" not in value and "\r" not in value


def values(answer):
    """NAME -> value to write (public settings, then the secret), every secret string to mask, and secret names not written."""
    secret = answer.get("secret")
    secret = secret if isinstance(secret, dict) else ({"secret": secret} if secret is not None else {})
    pairs = {name: value for name, value in (answer.get("settings") or {}).items() if writable(name, value)}
    pairs.update({name: value for name, value in secret.items() if writable(name, value)})
    unwritten = sorted(name for name, value in secret.items() if not writable(name, value))
    return pairs, sorted(set(strings(secret)), key=len, reverse=True), sorted(secret), unwritten


def line(name, value):
    # rer's env file takes one optional pair of quotes around a value; quote a value that would lose its own.
    quoted = len(value) > 1 and value[0] == value[-1] and value[0] in "'\""
    return f'{name}="{value}"' if quoted else f"{name}={value}"


def write(path, before, pairs):
    lines, done = [], set()
    for text in before or []:
        name = text.split("=", 1)[0]
        if "=" in text and name in pairs:
            if name not in done:
                lines.append(line(name, pairs[name]))
                done.add(name)
            continue
        lines.append(text)
    lines += [line(name, value) for name, value in pairs.items() if name not in done]
    temporary = f"{path}.{os.getpid()}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def parse(text):
    for candidate in (text, *reversed(text.splitlines())):
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def masked(text, secrets):
    for value in secrets:
        # Also as JSON writes it, for a value with a character JSON escapes.
        for form in (value, json.dumps(value)[1:-1]):
            if form:
                text = text.replace(form, "[credential]")
    return text


def main():
    path, command = arguments(sys.argv[1:])
    before = existing(path)
    if "--json" not in command:
        command = [*command, "--json"]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    except OSError as error:
        refuse(f"could not run {command[0]}: {error.strerror}; nothing was called")
    answer = parse(done.stdout)
    if answer is None:
        if done.stderr:
            sys.stderr.write(done.stderr)
        if not done.stdout.strip():
            refuse(f"the call gave no answer (exit {done.returncode})", done.returncode or 1)
        refuse(f"the call's answer ({len(done.stdout)} bytes) was not JSON and was not shown. If it issued a key, that "
               f"key is lost: run this again to replace it. Exit {done.returncode}.", done.returncode or 1)
    pairs, secrets, names, unwritten = values(answer)
    if done.stderr:
        sys.stderr.write(masked(done.stderr, secrets))
    if names:
        try:
            write(path, before, pairs)
        except OSError as error:
            refuse(f"could not write {path} ({error.strerror}); the new key was not shown and is lost: fix the file, then "
                   "run this again to replace it", 1)
        answer["secret"] = {name: "[not written: not a NAME=value setting]" if name in unwritten else f"[written to {path}]"
                            for name in names}
        answer["env_file"] = {"path": path, "names": sorted(pairs)}
    elif done.returncode == 0:
        sys.stderr.write(f"secret-to-file: the answer carried no secret; {path} is unchanged\n")
    sys.stdout.write(masked(json.dumps(answer, ensure_ascii=False), secrets) + "\n")
    sys.exit(done.returncode or (1 if unwritten else 0))


if __name__ == "__main__":
    main()
