"""Recognize the manager's ordinary release commands without running them."""

from pathlib import Path
import re
import shlex


WORKER_API = re.compile(r"/workers/scripts/[^/\s'\"?]+(?:/(?:versions|deployments))?\b")
MIGRATION_SCRIPT = re.compile(
    r"(?:[\w-]+:)*(?:migrate|migrations?)(?:[:_-][\w-]+)*"
)
READ_ONLY_MIGRATION_SCRIPTS = {
    "migrate:local", "migrations:prepare", "migrate:status", "migrations:list",
}
DRY_RUN_SCRIPTS = {"deploy", "deploy:cloudflare", "setup:cloudflare"}
DEPLOY_SCRIPTS = DRY_RUN_SCRIPTS | {"publish", "rollback", "artifact-deploy"}
PACKAGE_MANAGERS = {"npm", "npx", "pnpm", "bun", "bunx", "yarn"}
COMMAND_TOKEN = re.compile(
    r"(?P<comment>\#[^\n]*)|(?P<redirect>[0-9]*(?:&?>>?|<<<?)[>&|]?)|(?P<stop>[;&|()`\n])"
    r"|(?P<word>(?:\\.|'[^']*'|\"(?:\\.|[^\"\\])*\"|[^\s;&|()`<>\"'\\])+)", re.DOTALL,
)
SQL_TOKEN = re.compile(
    r"--[^\n]*|/\*.*?(?:\*/|$)|'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\""
    r"|`(?:``|[^`])*`|\[[^]]*\]|[A-Za-z_][\w$]*|;|\S", re.DOTALL,
)
SQL_WRITES = {"alter", "attach", "create", "delete", "detach", "drop", "insert", "pragma", "reindex", "replace", "update", "vacuum"}


def command_segments(command):
    """Keep quoted SQL and shell bodies whole and keep flags with their command."""
    words = []
    redirect = False
    for token in COMMAND_TOKEN.finditer(command):
        if token.lastgroup == "stop":
            if words:
                yield words
                words = []
            redirect = False
        elif token.lastgroup == "redirect":
            redirect = True
        elif token.lastgroup == "word":
            if not redirect:
                words.extend(shlex.split(token[0]))
            redirect = False
    if words:
        yield words


def options(args, value_options):
    positionals, flags = [], {}
    args = iter(args)
    for arg in args:
        if arg == "--":
            positionals.extend(args)
            break
        if arg.startswith("-"):
            key, sep, value = arg.partition("=")
            flags[key] = value if sep else next(args, "") if key in value_options else True
        else:
            positionals.append(arg)
    return positionals, flags


def option_enabled(flags, key):
    return flags.get(key) in (True, "true") and not flags.get("--no-" + key[2:])


def inline_select(sql):
    statement = []
    for token in SQL_TOKEN.findall(sql):
        if token.startswith(("--", "/*")):
            continue
        if token == ";":
            if statement and not select_statement(statement):
                return False
            statement = []
        else:
            statement.append(token.lower())
    return not statement or select_statement(statement)


def select_statement(tokens):
    return tokens[0] in {"select", "with"} and not SQL_WRITES.intersection(tokens)


def deploy_script(script, args):
    if args[:1] == ["--"]:
        args = args[1:]
    if script in DRY_RUN_SCRIPTS:
        return deploy_cli(args)
    return script in DEPLOY_SCRIPTS or (
        script not in READ_ONLY_MIGRATION_SCRIPTS and MIGRATION_SCRIPT.fullmatch(script) is not None
    )


def deploy_cli(args):
    _, flags = options(args, {
        "--answers", "--bind-address", "--config", "-c", "--cwd", "--env", "-e", "--env-file", "--environment",
        "--host", "--image", "--name", "--outdir", "--owner-name", "--put-back", "--secrets-file", "--var",
    })
    return not ({"-h", "--help"} & flags.keys() or option_enabled(flags, "--dry-run"))


def wrangler_mutation(args):
    verbs, flags = options(args, {"--config", "-c", "--cwd", "--env", "-e", "--name", "--command", "--file", "--persist-to"})
    if {"-h", "--help"} & flags.keys():
        return False
    if verbs[:1] in (["deploy"], ["publish"]) or verbs[:2] in (["versions", "upload"], ["pages", "deploy"]):
        return deploy_cli(args)
    if verbs[:1] in (["rollback"], ["delete"]) or verbs[:2] == ["versions", "deploy"]:
        return True
    if not (option_enabled(flags, "--remote") or option_enabled(flags, "--preview")):
        return False
    if verbs[:3] == ["d1", "migrations", "apply"]:
        return True
    if verbs[:2] == ["d1", "execute"]:
        return "--file" in flags or not (flags.get("--command") and inline_select(flags["--command"]))
    return False


def release_mutations(command, http_mutation):
    for words in command_segments(command):
        yield from inspect_invocation(words, http_mutation)


def inspect_invocation(words, http_mutation, context=(), tool=None):
    while words and (words[0] in {"env", "command", "exec", "time", "if", "then", "elif", "else", "do", "!", "{"}
                     or re.match(r"^[A-Za-z_][A-Za-z_0-9]*=", words[0])):
        word, *words = words
        if word.startswith("MANAGER_ROLL="):
            tool = word.partition("=")[2]
        else:
            context = (*context, word)
    if not words:
        return
    executable, *args = words
    name = Path(executable).name.split("@", 1)[0]
    if name in {"sh", "bash", "zsh"}:
        if len(args) >= 2 and re.fullmatch(r"-[a-zA-Z]*c", args[0]):
            body = args[1]
            for part in command_segments(body):
                # A grant's usual trampoline passes the command as the shell's positional arguments.
                if part in (["exec", "$@"], ["$@"]):
                    part = args[3:]
                yield from inspect_invocation(part, http_mutation, (*context, executable), tool)
        elif args and args[0].endswith(".sh"):
            yield from inspect_invocation(args[1:], http_mutation, (*context, executable, args[0]), tool)
        return
    if executable.endswith(".sh"):
        yield from inspect_invocation(args, http_mutation, (*context, executable), tool)
        return
    if name.startswith("python"):
        # long-run.py starts its command on its own and returns: judge what it starts as if it ran here.
        script = next((i for i, arg in enumerate(args) if not arg.startswith("-")), None)
        if script is not None and Path(args[script]).name == "long-run.py" and args[script + 1:script + 2] == ["start"] and "--" in args:
            split = args.index("--") + 1
            yield from inspect_invocation(args[split:], http_mutation, (*context, *words[:len(words) - len(args) + split]), tool)
        return
    if name == "rer":
        args = leading_options(args, {"--cwd"})
        prefix = words[:len(words) - len(args)]
        if (args[:2] == ["business", "run"] or args[:1] == ["queue"]) and "--" in args:
            split = args.index("--") + 1
            yield from inspect_invocation(args[split:], http_mutation, (*context, *prefix, *args[:split]), tool)
            return
        if args[:1] in (["pnpm"], ["wrangler"]):
            yield from inspect_invocation(args, http_mutation, (*context, *prefix), tool)
            return
        if args[:2] == ["run", "--script"]:
            yield from inspect_invocation(args[2:], http_mutation, (*context, *prefix, *args[:2]), tool)
            mutation = script_mutation(args[2:])
        elif len(args) >= 2 and args[0] == "run":
            mutation = deploy_script(args[1], args[2:])
        else:
            mutation = args[:1] == ["deploy"] and deploy_cli(args[1:])
    elif name in PACKAGE_MANAGERS:
        args = package_args(args)
        mode = args[0] if args and args[0] in {"exec", "dlx", "x", "run", "run-script"} else ""
        if mode:
            args = args[1:]
        if mode in {"exec", "dlx", "x"}:
            args = package_args(args)
        if not args:
            return
        if mode in {"exec", "dlx", "x"} or name in {"npx", "bunx"} or Path(args[0]).name.split("@", 1)[0] in {"rer", "wrangler"}:
            prefix = words[:len(words) - len(args)]
            yield from inspect_invocation(args, http_mutation, (*context, *prefix), tool)
            mutation = deploy_script(args[0], args[1:])
        elif not mode and args[0] == "publish":
            mutation = deploy_cli(args[1:])
        else:
            mutation = deploy_script(args[0], args[1:])
    elif name == "wrangler":
        mutation = wrangler_mutation(args)
    elif name == "node":
        mutation = script_mutation(args)
    else:
        mutation = (
            name in {"curl", "wget"} and any(WORKER_API.search(word) for word in args)
            and http_mutation.search(shlex.join(words)) is not None
        )
    if mutation:
        marker = [f"MANAGER_ROLL={tool}"] if tool and re.fullmatch(r"[A-Za-z0-9_-]+", tool) else []
        yield shlex.join([*marker, *context, *words]), bool(marker)


def package_args(args):
    return leading_options(args, {"--dir", "-C", "--cwd", "--prefix", "--filter", "-F", "--package", "-p"})


def leading_options(args, value_options):
    args = list(args)
    while args and args[0].startswith("-"):
        flag = args.pop(0)
        if flag == "--":
            break
        if args and flag in value_options:
            args.pop(0)
    return args


def script_mutation(args):
    if not args:
        return False
    name, *args = args
    if name.endswith(("/wrangler-dist/cli.js", "/wrangler.js", "/wrangler.cjs")):
        return wrangler_mutation(args)
    if Path(name).name == "rer.mjs":
        args = leading_options(args, {"--cwd"})
        return args[:1] == ["deploy"] and deploy_cli(args[1:])
    if name.endswith("scripts/deployment/deploy.mjs"):
        return args[:1] == ["deploy"]
    return name.endswith(("scripts/deploy.mjs", "scripts/setup.mjs")) and deploy_cli(args)
