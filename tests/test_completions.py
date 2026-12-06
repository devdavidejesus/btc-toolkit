"""The static shell completions must offer exactly the commands, options, network values and value-taking options
that the CLI parser defines."""

import argparse
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from btc_toolkit.cli import build_parser

COMPLETIONS = Path(__file__).resolve().parent.parent / "completions"


def _parser_surface() -> dict:
    """What the CLI accepts, read from the parser itself: top-level options, per-command options (short and long),
    the -n values, and every option that takes one value (argparse nargs None)."""
    parser = build_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    commands = {name: cmd._actions for name, cmd in sub.choices.items()}
    value_opts = {
        opt
        for actions in [parser._actions, *commands.values()]
        for action in actions if action.option_strings and action.nargs is None
        for opt in action.option_strings
    }
    network = next(a for a in commands["tx"] if "--network" in a.option_strings)
    return {
        "top": {opt for action in parser._actions for opt in action.option_strings},
        "flags": {name: {opt for a in actions for opt in a.option_strings} for name, actions in commands.items()},
        "networks": set(network.choices),
        "values": value_opts,
    }


def _bash_surface(commands: list[str]) -> dict:
    text = (COMPLETIONS / "btc-toolkit.bash").read_text(encoding="utf-8")
    top = re.search(r'compgen -W "\$\{commands\}([^"]*)"', text).group(1).split()
    base = set(re.search(r'^\s*flags="([^"$]+)"', text, re.M).group(1).split())
    extra = {m.group(1): set(m.group(2).split())
             for m in re.finditer(r'^\s*([\w*]+)\)\s+flags="\$\{flags\} ([^"]+)"', text, re.M)}
    plain = set(re.findall(r'^\s*(\w+)\)\s+;;', text, re.M))
    flags = {name: base if name in plain else base | extra.get(name, extra["*"]) for name in commands}
    # Option labels of the case statement that completes the value of an option.
    labels = re.findall(r"^\s*(-{1,2}\w[\w-]*(?:\|-{1,2}\w[\w-]*)*)\)", text, re.M)
    networks = re.search(r'--network\)\s+COMPREPLY=\(\s*\$\(compgen -W "([^"]*)"', text).group(1).split()
    return {
        "top": {w for w in top if w.startswith("-")},
        "flags": flags,
        "networks": set(networks),
        "values": {opt for label in labels for opt in label.split("|")},
    }


# One _arguments entry: '(-n --network)'{-n,--network}'[desc]:message:action' or '--json[desc]'.
_ZSH_ENTRY = re.compile(r"(?:'\([^)']*\)')?(\{[^}]*\}|--?\w[\w-]*)'?\[[^\]]*\](:[^']*)?")


def _zsh_entries(block: str) -> list[tuple[list[str], str]]:
    out = []
    for m in _ZSH_ENTRY.finditer(block):
        name = m.group(1)
        names = name.strip("{}").split(",") if name.startswith("{") else [name]
        out.append((names, m.group(2) or ""))
    return out


def _zsh_surface(commands: list[str]) -> dict:
    text = (COMPLETIONS / "btc-toolkit.zsh").read_text(encoding="utf-8")
    top = set(re.findall(r"'(--?[\w-]+):", re.search(r"options=\((.*?)\)\n", text, re.S).group(1)))
    common = _zsh_entries(re.search(r"common=\((.*?)\n\s*\)", text, re.S).group(1))
    branches = {m.group(1): m.group(2) for m in re.finditer(r"^\s{8}([\w*]+)\)\n(.*?);;", text, re.M | re.S)}
    flags = {}
    for name in commands:
        body = branches.get(name, branches["*"])
        entries = (common if "$common" in body else []) + _zsh_entries(body)
        flags[name] = {opt for names, _ in entries for opt in names}
    every = common + [e for body in branches.values() for e in _zsh_entries(body)]
    return {
        "top": top,
        "flags": flags,
        "networks": set(re.search(r":network:\(([^)]*)\)", text).group(1).split()),
        "values": {opt for names, spec in every if spec for opt in names},
    }


def _fish_surface(commands: list[str]) -> dict:
    text = (COMPLETIONS / "btc-toolkit.fish").read_text(encoding="utf-8")
    variables = {m.group(1): set(m.group(2).split())
                 for m in re.finditer(r"^\s*set\s+-l\s+(\w+)\s+(.+)$", text, re.M)}
    top: set[str] = set()
    flags: dict[str, set[str]] = {name: set() for name in commands}
    networks: set[str] = set()
    values: set[str] = set()
    for line in text.splitlines():
        if not line.startswith("complete -c btc-toolkit") or not re.search(r"\s-[sl]\s", line):
            continue
        short = {f"-{s}" for s in re.findall(r"\s-s\s+(\w+)", line)}
        opts = short | {f"--{x}" for x in re.findall(r"\s-l\s+([\w-]+)", line)}
        if "__fish_use_subcommand" in line:
            top |= opts
        else:
            for token in re.search(r'__fish_seen_subcommand_from ([^"\']+)', line).group(1).split():
                targets = variables.get(token[1:], set()) if token.startswith("$") else {token}
                for name in targets & set(commands):
                    flags[name] |= opts
        if re.search(r"\s-[xr](\s|$)", line.split(" -d ")[0]):
            values |= opts
        if re.search(r"\s-l network\s", line):
            networks = set(re.search(r'-a "([^"]*)"', line).group(1).split())
    return {"top": top, "flags": flags, "networks": networks, "values": values}


class TestCompletions(unittest.TestCase):
    def setUp(self) -> None:
        self.spec = _parser_surface()
        self.cli = self.spec["flags"]

    def _assert_matches(self, got: dict) -> None:
        self.assertEqual(got["top"], self.spec["top"], "top-level options")
        self.assertEqual(got["flags"], self.cli, "per-command options")
        self.assertEqual(got["networks"], self.spec["networks"], "-n values")
        self.assertEqual(got["values"], self.spec["values"], "options that take a value")

    def test_bash_commands(self) -> None:
        text = (COMPLETIONS / "btc-toolkit.bash").read_text(encoding="utf-8")
        listed = re.search(r'commands="([^"]+)"', text).group(1).split()
        self.assertEqual(sorted(listed), sorted(self.cli))

    def test_zsh_commands(self) -> None:
        text = (COMPLETIONS / "btc-toolkit.zsh").read_text(encoding="utf-8")
        listed = re.findall(r"^\s+'(\w+):", text, re.M)
        self.assertEqual(sorted(listed), sorted(self.cli))

    def test_fish_commands(self) -> None:
        text = (COMPLETIONS / "btc-toolkit.fish").read_text(encoding="utf-8")
        listed = re.findall(r"complete -c btc-toolkit -n ['\"]__fish_use_subcommand['\"] -a (\w+)", text)
        self.assertEqual(sorted(listed), sorted(self.cli))

    def test_bash_matches_parser(self) -> None:
        self._assert_matches(_bash_surface(list(self.cli)))

    def test_zsh_matches_parser(self) -> None:
        self._assert_matches(_zsh_surface(list(self.cli)))

    def test_fish_matches_parser(self) -> None:
        self._assert_matches(_fish_surface(list(self.cli)))


# Typed so far -> what Tab must produce. Options after the subcommand and after an operand are the cases a static
# check cannot see: in 1.8.1 zsh completed command names but no option at all.
CASES = [
    ("btc-toolkit ver", "verify"),
    ("btc-toolkit tx --in", "--inputs"),
    ("btc-toolkit tx abc --out", "--outputs"),
    ("btc-toolkit block 0 -n s", "signet"),
    ("btc-toolkit decode --tx", "--txid"),
    ("btc-toolkit --ver", "--version"),
    ("btc-toolkit tx -", "-n"),
]

_ZSH = r"""
zmodload zsh/zpty
zpty z 'TERM=dumb zsh -f -i'
zpty -w z "fpath=($1 \$fpath); autoload -Uz compinit; compinit -u -D; PS1='> '; unsetopt beep; btc-toolkit(){ :; }"
zpty -w -n z "$2"$'\t'
local out='' chunk
for i in {1..100}; do
  zpty -r -t z chunk && out+=$chunk
  [[ $out == *"$3"* ]] && break
  sleep 0.1
done
zpty -d z
print -r -- "$out"
"""

_BASH = r"""
source "$1"
fn=$(complete -p btc-toolkit | sed -E 's/.*-F ([^ ]+).*/\1/')
read -r -a COMP_WORDS <<< "$2"
case "$2" in *" ") COMP_WORDS+=("") ;; esac
COMP_CWORD=$(( ${#COMP_WORDS[@]} - 1 ))
COMP_LINE="$2"; COMP_POINT=${#COMP_LINE}; COMPREPLY=()
"$fn" btc-toolkit "${COMP_WORDS[$COMP_CWORD]}" "${COMP_WORDS[$((COMP_CWORD - 1))]}"
echo "${COMPREPLY[*]}"
"""


@unittest.skipIf(os.name == "nt", "POSIX shells only")
class TestCompletionsInRealShells(unittest.TestCase):
    """Press Tab in a real zsh, bash and fish: the completion scripts must complete commands, options and values."""

    def test_zsh(self) -> None:
        zsh = shutil.which("zsh")
        if zsh is None:
            self.skipTest("zsh not installed")
        fdir = self.enterContext(tempfile.TemporaryDirectory())
        shutil.copy(COMPLETIONS / "btc-toolkit.zsh", Path(fdir) / "_btc-toolkit")  # the name zsh looks for
        for typed, expected in CASES:
            with self.subTest(typed=typed):
                out = subprocess.run([zsh, "-f", "-c", _ZSH, "zsh", fdir, typed, expected],
                                     capture_output=True, text=True, timeout=60).stdout
                self.assertIn(expected, out)

    def test_bash(self) -> None:
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("bash not installed")
        script = str(COMPLETIONS / "btc-toolkit.bash")
        for typed, expected in CASES:
            with self.subTest(typed=typed):
                out = subprocess.run([bash, "-c", _BASH, "bash", script, typed],
                                     capture_output=True, text=True, timeout=60).stdout
                self.assertIn(expected, out.split())

    def test_fish(self) -> None:
        fish = shutil.which("fish")
        if fish is None:
            self.skipTest("fish not installed")
        script = str(COMPLETIONS / "btc-toolkit.fish")
        for typed, expected in CASES:
            with self.subTest(typed=typed):
                out = subprocess.run([fish, "--no-config", "-c", "source $argv[1]; complete -C $argv[2]",
                                      script, typed], capture_output=True, text=True, timeout=60).stdout
                self.assertIn(expected, [line.split("\t")[0] for line in out.splitlines()])


if __name__ == "__main__":
    unittest.main()
