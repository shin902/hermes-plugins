"""Block foreground sleeps: they freeze the chat, and a completion notice makes them pointless."""

import re
import shlex

MESSAGE = (
    "Blocked: a foreground sleep freezes the user's chat. Do not wait for a fixed time. "
    "Run the command itself (without the sleep) with background=true, notify=true and end your turn; "
    "you are notified when it finishes. Do not retry with another way of waiting."
)
MIN_SECONDS = 1
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
PREFIXES = {"do", "then", "else", "elif", "if", "while", "until", "{", "!", "time", "exec", "command", "sudo", "env", "nohup"}
SEPARATORS = set("();<>|&\n")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?^\s*\2[ \t]*$", re.S | re.M)
PYTHON_SLEEP = re.compile(r"^[^#\n]*\bsleep\(\s*(\d+(?:\.\d+)?)", re.M)


def _seconds(word):
    if word == "infinity":
        return float("inf")
    match = re.fullmatch(r"(\d+(?:\.\d+)?|\.\d+)([smhd]?)", word)
    return float(match[1]) * UNITS[match[2]] if match else 0


def _tokens(command):
    text = HEREDOC.sub(lambda m: m[3] + "\n", command)
    text = re.sub(r"^\s*#.*$", "", text, flags=re.M).replace("\\\n", " ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars="();<>|&\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:  # unbalanced quotes: the shell will report it
        return []


def shell_sleeps(command):
    """True when the command itself waits in sleep for MIN_SECONDS or more."""
    tokens = _tokens(command)
    at_command = True
    for i, token in enumerate(tokens):
        if token and set(token) <= SEPARATORS:
            at_command = True
            continue
        if at_command and token.rsplit("/", 1)[-1] == "sleep":
            total, end = 0, i + 1
            while end < len(tokens) and not set(tokens[end]) <= SEPARATORS:
                total += _seconds(tokens[end])
                end += 1
            if total >= MIN_SECONDS and tokens[end:end + 1] != ["&"]:
                return True
        if re.fullmatch(r"-\w*c", token) and i and tokens[i - 1].rsplit("/", 1)[-1] in {"bash", "sh", "zsh"}:
            if any(shell_sleeps(script) for script in tokens[i + 1:i + 2]):
                return True
        at_command = at_command and (token in PREFIXES or bool(re.match(r"\w+=", token)))
    return False


def pre_tool_call(tool_name="", args=None, **_):
    args = args if isinstance(args, dict) else {}
    if tool_name == "terminal" and not args.get("background"):
        blocked = shell_sleeps(str(args.get("command") or ""))
    elif tool_name == "execute_code":
        blocked = any(float(n) >= MIN_SECONDS for n in PYTHON_SLEEP.findall(str(args.get("code") or "")))
    else:
        return None
    return {"action": "block", "message": MESSAGE} if blocked else None
