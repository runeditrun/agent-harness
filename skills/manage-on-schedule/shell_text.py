"""Read a Bash line as the shell would, and blank the text it will never run, so the pass guard judges actions, not words.

Blanked: comments; a search's pattern; and, where nothing can run it, text only written out (a `cat`/`tee` here-document,
`echo`/`printf` words, a commit message). Everything else is returned as it was: shell and interpreter here-documents, `-c`
strings, `$(...)`, backticks, anything piped on to another program. Text that cannot be read with certainty is returned whole.
Words piped or here-stringed into a shell are repeated as lines of their own, so the rules read them as commands.
"""

import re


ASSIGNMENT = re.compile(r"[A-Za-z_]\w*\+?=")
LEADING = {"if", "then", "elif", "else", "do", "while", "until", "!", "{", "time"}
CLOSERS = {"}", "done", "fi", ")"}
# What written text may flow on to and still never run.
SINKS = {"cat", "tee", "head", "tail", "wc", "grep", "sort", "uniq", "cut", "tr", "column"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
INTERPRETER = re.compile(r"(?:ba|z|da|k)?sh|source|\.|eval|xargs|node|ruby|perl|python[\d.]*")
# Programs that cannot send a request: their -d, -F or -T is not curl's.
LOCAL = {"tr", "cut", "grep", "egrep", "fgrep", "rg", "date", "ls", "base64", "sort", "uniq", "head", "tail", "wc", "du", "df",
         "test", "[", "read", "awk", "sed", "git", "file", "stat", "find", "xxd", "od", "diff", "cmp", "jq", "tar", "unzip"}


class Unreadable(Exception):
    pass


class Word:
    def __init__(self, start):
        self.start, self.value, self.literals = start, "", []


class Command:
    def __init__(self, depth):
        self.depth, self.words, self.redirects, self.heredocs, self.piped = depth, [], [], [], False

    def program(self):
        """(name, words after it), past assignments and the shell's own keywords."""
        for index, word in enumerate(self.words):
            if not (ASSIGNMENT.match(word.value) or word.value in LEADING):
                return word.value.rsplit("/", 1)[-1], self.words[index + 1:]
        return (self.words[-1].value if self.words else ""), []


class Reader:
    def __init__(self, text):
        self.text, self.at = text, 0
        self.commands, self.comments, self.functions = [], [], set()

    def peek(self, prefix):
        return self.text.startswith(prefix, self.at)

    def script(self, depth, closer=None):
        """Read commands until `closer` (the end of a substitution) or the end of the text."""
        command, pending = Command(depth), []

        def end(piped=False):
            nonlocal command
            if command.words or command.redirects or command.heredocs:
                command.piped = piped
                self.commands.append(command)
            command = Command(depth)

        while self.at < len(self.text):
            char = self.text[self.at]
            if closer and char == closer:
                self.at += 1
                end()
                return
            if char in " \t\r":
                self.at += 1
            elif char == "#":
                stop = self.text.find("\n", self.at)
                stop = len(self.text) if stop < 0 else stop
                if closer == "`" and "`" in self.text[self.at:stop]:
                    stop = self.text.index("`", self.at)
                self.comments.append((self.at, stop))
                self.at = stop
            elif char == "\n":
                self.at += 1
                end()
                for heredoc in pending:
                    self.body(depth, heredoc)
                pending = []
            elif self.peek("((") and not command.words:
                self.arithmetic(depth)
            elif self.peek("<(") or self.peek(">("):
                if char == ">":
                    raise Unreadable("output fed to a program")
                self.at += 2
                self.script(depth + 1, ")")
            elif char in "<>" or self.peek("&>"):
                operator = re.compile(r"<<<|<<-|<<|<>|<&|<|&>>|&>|>>|>&|>\||>").match(self.text, self.at)[0]
                self.at += len(operator)
                while self.at < len(self.text) and self.text[self.at] in " \t":
                    self.at += 1
                if operator in ("<<", "<<-"):
                    start = self.at
                    target = self.word(depth)
                    quoted = any(mark in self.text[start:self.at] for mark in "'\"\\")
                    heredoc = {"end": target.value, "tabs": operator == "<<-", "quoted": quoted, "body": (0, 0), "inner": []}
                    command.heredocs.append(heredoc)
                    pending.append(heredoc)
                else:
                    command.redirects.append((operator, self.word(depth)))
            elif char in ";&|":
                operator = re.compile(r";;&|;;|;&|;|&&|&|\|\||\|&|\|").match(self.text, self.at)[0]
                self.at += len(operator)
                end(piped=operator in ("|", "|&"))
            elif char == "(":
                if command.words and not command.words[-1].value.endswith("="):
                    empty = re.compile(r"\(\s*\)").match(self.text, self.at)
                    if not empty:
                        raise Unreadable("an unexpected bracket")
                    self.functions.add(command.words[-1].value)
                    self.at = empty.end()
                    command.words.clear()
                    continue
                self.at += 1
                if command.words:  # an array's members: read for what they run, never blanked
                    self.script(depth + 1, ")")
                    continue
                self.script(depth, ")")
                closing = Word(self.at)
                closing.value = ")"
                command.words.append(closing)
            elif char == ")":
                raise Unreadable("an unmatched bracket")
            else:
                command.words.append(self.word(depth))
        if closer:
            raise Unreadable("an open substitution")
        end()

    def arithmetic(self, depth):
        self.at += 2
        level = 2
        while level:
            if self.at >= len(self.text):
                raise Unreadable("open arithmetic")
            if self.peek("$(") and not self.peek("$(("):
                self.at += 2
                self.script(depth + 1, ")")
                continue
            level += {"(": 1, ")": -1}.get(self.text[self.at], 0)
            self.at += 1

    def expansion(self, depth):
        """At a `$` or a backtick: read what it runs. False when it is a plain character."""
        if self.peek("$(("):
            self.at += 1
            self.arithmetic(depth)
        elif self.peek("$(") or self.peek("`"):
            closer = ")" if self.peek("$(") else "`"
            self.at += 2 if closer == ")" else 1
            self.script(depth + 1, closer)
        elif self.peek("${"):
            self.at += 2
            while not self.peek("}"):
                if self.at >= len(self.text):
                    raise Unreadable("an open expansion")
                if not self.expansion(depth):
                    self.at += 1
            self.at += 1
        else:
            return False
        return True

    def word(self, depth):
        word = Word(self.at)
        run = self.at  # the start of the literal text not yet recorded

        def literal(stop):
            if stop > run:
                word.literals.append((run, stop))
                word.value += self.text[run:stop]

        while self.at < len(self.text):
            char = self.text[self.at]
            if char in " \t\r\n;&|<>()" or (char == "`" and depth and self.in_backticks(word.start)):
                break
            if char == "\\":
                literal(self.at)
                run, self.at = self.at + 1, self.at + 2
            elif char == "'" or self.peek("$'"):
                literal(self.at)
                ansi = char == "$"
                self.at += 2 if ansi else 1
                run = self.at
                while not self.peek("'"):
                    if self.at >= len(self.text):
                        raise Unreadable("an open quote")
                    self.at += 2 if ansi and self.peek("\\") else 1
                literal(self.at)
                self.at += 1
                run = self.at
            elif char == '"':
                literal(self.at)
                self.at += 1
                run = self.at
                while not self.peek('"'):
                    if self.at >= len(self.text):
                        raise Unreadable("an open quote")
                    if self.peek("\\"):
                        self.at += 2
                        continue
                    if self.text[self.at] in "$`":
                        before = self.at
                        literal(before)
                        if self.expansion(depth):
                            word.value += self.text[before:self.at]
                            run = self.at
                            continue
                        run = before
                    self.at += 1
                literal(self.at)
                self.at += 1
                run = self.at
            elif char in "$`":
                before = self.at
                literal(before)
                if self.expansion(depth):
                    word.value += self.text[before:self.at]
                    run = self.at
                else:
                    run, self.at = before, before + 1
            else:
                self.at += 1
        literal(self.at)
        if self.at == word.start:
            raise Unreadable("a missing word")
        return word

    def in_backticks(self, start):
        return self.text.count("`", 0, start) % 2 == 1

    def body(self, depth, heredoc):
        start = self.at
        while self.at < len(self.text):
            stop = self.text.find("\n", self.at)
            stop = len(self.text) if stop < 0 else stop
            line = self.text[self.at:stop]
            if (line.lstrip("\t") if heredoc["tabs"] else line) == heredoc["end"]:
                heredoc["body"] = (start, self.at)
                self.at = stop + 1
                break
            self.at = stop + 1
        else:
            heredoc["body"] = (start, len(self.text))
        if not heredoc["quoted"]:  # the shell runs the substitutions in an unquoted body
            after, self.at = self.at, start
            while self.at < heredoc["body"][1]:
                before = self.at
                if self.peek("\\"):
                    self.at += 2
                elif self.text[self.at] in "$`" and self.expansion(depth):
                    heredoc["inner"].append((before, self.at))
                else:
                    self.at += 1
            self.at = after


def gaps(span, kept):
    start, stop = span
    for left, right in kept:
        if left > start:
            yield start, left
        start = max(start, right)
    if stop > start:
        yield start, stop


def commit_words(args):
    """The words of `git commit`, past git's own options, else None."""
    index = 0
    while index < len(args) and args[index].value.startswith("-"):
        index += 2 if args[index].value in ("-C", "-c") else 1
    return (args[index].value, args[index + 1:]) if index < len(args) else (None, [])


def search_patterns(name, args):
    """The words a search looks for; the paths it reads stay."""
    if name == "git":
        verb, args = commit_words(args)
        if verb != "grep":
            return []
    elif name not in {"grep", "egrep", "fgrep", "rg"}:
        return []
    patterns, positional, named, index = [], [], False, 0
    valued = r"-[A-Za-z]*[ABCmdDf]|--(?:max-count|file)" if name != "rg" else r"-[A-Za-z]*[ABCmdfgtTMEj]|--(?:max-count|file|glob|type|max-depth)"
    while index < len(args):
        value = args[index].value
        if value == "--":
            positional += args[index + 1:]
            break
        if value == "--files":
            named = True
        elif value.startswith("--regexp="):
            patterns.append(args[index])
            named = True
        elif re.fullmatch(r"-[A-Za-z]*e|--regexp", value):
            patterns += args[index + 1:index + 2]
            named, index = True, index + 1
        elif re.fullmatch(valued, value):
            named = named or value.endswith(("f", "--file"))
            index += 1
        elif not value.startswith("-") or value == "-":
            positional.append(args[index])
        index += 1
    return patterns if named else positional[:1]


def written_words(command):
    """The words a command only prints or records."""
    name, args = command.program()
    if name == "echo":
        return args
    if name == "printf" and not any(word.value == "-v" for word in args):
        return args
    if name == "git":
        verb, rest = commit_words(args)
        if verb == "commit":
            return [rest[i + 1] for i, word in enumerate(rest[:-1]) if re.fullmatch(r"-[a-zA-Z]*m|--message", word.value)]
    return []


def takes_text(command):
    name, args = command.program()
    if name in {"cat", "tee"}:
        return True
    return name == "git" and commit_words(args)[0] == "commit"


def base(word):
    return word.value.rstrip("/").rsplit("/", 1)[-1]


def may_run_what_it_writes(commands):
    """True when a file this line writes is also one it could run."""
    written, run = set(), set()
    for index, command in enumerate(commands):
        name, args = command.program()
        written |= {base(word) for operator, word in command.redirects if ">" in operator and not word.value.isdigit()}
        if INTERPRETER.fullmatch(name):  # `sh < file` runs the file; `wc -l < file` only reads it
            run |= {base(word) for operator, word in command.redirects if operator in ("<", "<>")}
        if name == "tee":
            written |= {base(word) for word in args if not word.value.startswith("-")}
        words = command.words
        if command.depth:
            run |= {base(word) for word in words}
        run |= {base(word) for word in words if word.value.startswith("./")}
        run.add(name)
        for at, word in enumerate(words):
            if INTERPRETER.fullmatch(base(word)):
                run |= {base(next_word) for next_word in [w for w in words[at + 1:] if not w.value.startswith("-")][:1]}
        if command.piped:
            later = index + 1
            while later < len(commands) and (commands[later].depth > command.depth or commands[later - 1].piped):
                if INTERPRETER.fullmatch(commands[later].program()[0]):
                    run |= {base(word) for word in words}
                later += 1
    return bool(written & run - {"null"})


def stays_text(commands, index):
    """True when what this command prints goes nowhere that runs it."""
    depth = commands[index].depth
    while commands[index].piped:
        index += 1
        while index < len(commands) and commands[index].depth > depth:
            index += 1
        if index >= len(commands) or commands[index].program()[0] not in SINKS:
            return False
    return True


def shell_comments(text, command):
    """Comments in a shell's quoted here-document: an apostrophe in one would hide the lines after it from the rules."""
    spans = []
    for heredoc in command.heredocs:
        if heredoc["quoted"]:
            start, stop = heredoc["body"]
            body = Reader(text[start:stop])
            try:
                body.script(0)
            except (Unreadable, RecursionError, IndexError):
                continue
            spans += [(start + left, start + right) for left, right in body.comments]
    return spans


def fed_to_a_shell(commands):
    """Lines a shell is handed as text, by a pipe from `echo`/`printf` or a here-string: the rules read them as commands."""
    lines = []
    for index, command in enumerate(commands):
        name, args = command.program()
        if name in SHELLS:
            lines += [word.value for operator, word in command.redirects if operator == "<<<"]
        elif name in {"echo", "printf"}:
            later = index
            while commands[later].piped and later + 1 < len(commands):
                later += 1
                if any(base(word) in SHELLS for word in commands[later].words):
                    lines.append(" ".join(word.value for word in args))
                    break
    return lines


def executed(text):
    """`text` with what the shell will never run blanked, and what it feeds a shell added as lines of its own;
    `text` itself when that cannot be told."""
    reader = Reader(text)
    try:
        reader.script(0)
    except (Unreadable, RecursionError, IndexError):
        return text
    commands = reader.commands
    if any(command.program()[0] in {"case", "coproc", "function", "alias"} for command in commands):
        return text
    blank = list(reader.comments)
    for command in commands:
        for word in search_patterns(*command.program()):
            blank += word.literals
        if command.program()[0] in SHELLS:
            blank += shell_comments(text, command)
    # A group or loop that is piped on takes its inner commands' output with it, and so does a call to a function.
    output_flows_on = any(
        command.words and (command.words[0].value in CLOSERS and not stays_text(commands, index)
                           or command.program()[0] in reader.functions and (command.depth or not stays_text(commands, index)))
        for index, command in enumerate(commands))
    if not output_flows_on and not may_run_what_it_writes(commands):
        for index, command in enumerate(commands):
            if command.depth or not stays_text(commands, index):
                continue
            for word in written_words(command):
                blank += word.literals
            if takes_text(command):
                for heredoc in command.heredocs:
                    blank += gaps(heredoc["body"], heredoc["inner"])
    kept, done = [], 0
    for start, stop in sorted(blank):
        if start >= done:
            kept += [text[done:start], "_\n" if "\n" in text[start:stop] else "_"]
            done = stop
    return "\n".join(["".join(kept) + text[done:], *fed_to_a_shell(commands)])


def sending_flags(text):
    """`text` without the options of programs that cannot send a request, for the rule that reads curl's write flags."""
    reader = Reader(text)
    try:
        reader.script(0)
    except (Unreadable, RecursionError, IndexError):
        return text
    blank = []
    for command in reader.commands:
        name, args = command.program()
        if name in LOCAL:
            for word in args:
                if word.value.startswith("-"):
                    blank += word.literals
        elif name == "rer":  # rer's --json selects its output format; it is not curl's --json body
            for word in args:
                if word.value == "--json":
                    blank += word.literals
    kept, done = [], 0
    for start, stop in sorted(blank):
        if start >= done:
            kept += [text[done:start], "_"]
            done = stop
    return "".join(kept) + text[done:]
