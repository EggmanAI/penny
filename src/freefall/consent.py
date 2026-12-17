"""When Penny asks before acting, and in what words.

The safety gate decides what is risky. Here only two harmless things it cannot tell apart from risky ones are let
through, and only when the user's own request says so: Enter after a search or an address, and closing what they asked
to close. Everything that sends, deletes, buys or signs in still asks."""

from __future__ import annotations

import re

from .commands import Command, describe_command

TEXT_VERBS = {"type", "el_type"}
_RISKY = re.compile(
    r"\b(?:send|message|msg|reply|respond|text|e-?mail|mail|post|comment|submit|publish|tweet|dm|chat|buy|purchase|pay|order|check ?out|book|"
    r"subscribe|delete|remove|uninstall|erase|sign|log ?in|password|transfer|donate|bid|trade|sell|apply|accept|agree|tell|invite|call|share|"
    r"upload|vote|write to|say to|fill)\b", re.I)
_LOOKING = re.compile(r"\b(?:search|look(?:ing)? (?:up|for)|google|youtube|find|go to|open|navigate|visit|watch|play|website|web ?site|wikipedia|browse)\b", re.I)
_CLOSING = re.compile(r"\b(?:close|exit|quit)\b", re.I)
_PEOPLE = re.compile(r"message|reply|comment|chat|send|compose|mail|post|discord|whatsapp|terminal|powershell|command", re.I)
_CLOSERS = ({"control", "w"}, {"control", "f4"}, {"option", "f4"}, {"alt", "f4"}, {"ctrl", "w"}, {"ctrl", "f4"})


def asked_for(cmd: Command, reason: str, task: str, typed: str = "") -> bool:
    """The user's request already says yes to this, and nothing is lost by it."""
    if "risk " in reason or "risk score" in reason or _RISKY.search(task):
        return False
    if "quits or closes" in reason:
        return bool(_CLOSING.search(task)) and cmd.verb == "press" and set(cmd.args["keys"]) in _CLOSERS
    if cmd.verb == "press":
        enters = set(cmd.args["keys"]) == {"return"} and ("element is unknown" in reason or "Return may send" in reason)
    else:
        typed = str(cmd.args.get("text", "")) if cmd.verb in TEXT_VERBS else ""
        enters = typed.count("\n") == 1 and typed.endswith("\n") and "presses Return" in reason
    line = typed.strip()
    return enters and 0 < len(line) < 200 and "\n" not in line and bool(_LOOKING.search(task)) and not _PEOPLE.search(reason)


def question(cmd: Command, reason: str) -> str:
    """What she asks, in words anybody can answer with yes or no."""
    if m := re.search(r'\((?:[\w ]+ )?"([^"]{1,60})', describe_command(cmd)):
        verb = "type into" if cmd.verb in TEXT_VERBS else "press"
        return f"Should I {verb} {m[1].strip()}?"
    if "quits or closes" in reason:
        return "Should I close this?"
    if "deletes" in reason:
        return "Should I delete it?"
    if "sends" in reason or "may send" in reason:
        return "Should I press Enter? That may send it."
    if "locks" in reason or "opens Run" in reason:
        return "Should I use that system shortcut?"
    if cmd.verb in TEXT_VERBS:
        return "Should I type this and press Enter?" if "Return" in reason else "Should I type this?"
    if cmd.verb == "press" and "return" in cmd.args["keys"]:
        return "Should I press Enter?"
    if "risk" in reason:
        return "This may send, delete or pay for something. Should I do it?"
    return "Should I do that?"

