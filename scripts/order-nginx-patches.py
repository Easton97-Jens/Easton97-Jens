#!/usr/bin/env python3
"""Order selected NGINX patches from a pinned OpenResty recipe, without running it.

Only the NGINX section and its version-test idioms are interpreted as data.
Unsupported control flow, ambiguous applications and unknown selections fail.
Optional extra-order data has three columns: KEY before|after ANCHOR (or *).
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import shlex
import sys


KEY = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\Z")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\Z")
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))\Z")
VERSION_TOKEN = r"(?:\$\{(?:main_ver|ver)\}|\$(?:main_ver|ver)|[0-9]+\.[0-9]+\.[0-9]+)"
PATCH_PATH = re.compile(
    r"(?:\$root|\$\{root\})/patches/nginx/(?P<directory>" + VERSION_TOKEN + r")/nginx-"
    r"(?P<version>" + VERSION_TOKEN + r")-(?P<key>[A-Za-z0-9_][A-Za-z0-9_.-]*)\.patch\Z"
)


class RecipeError(ValueError):
    pass


def conjunction(left, right):
    if left is False or right is False:
        return False
    return None if left is None or right is None else True


def disjunction(left, right):
    if left is True or right is True:
        return True
    return None if left is None or right is None else False


def negate(value):
    return None if value is None else not value


def shell_words(line):
    lexer = shlex.shlex(line, posix=True, punctuation_chars="<>|;&")
    lexer.whitespace_split = True
    lexer.commenters = "#"
    return list(lexer)


def logical_lines(text):
    pending = ""
    first = 0
    for number, line in enumerate(text.splitlines(), 1):
        if not pending:
            first = number
        if line.endswith("\\"):
            pending += line[:-1] + " "
        else:
            yield first, pending + line
            pending = ""
    if pending:
        raise RecipeError(f"Recipe line {first}: unterminated continuation")


def selected_keys(text):
    result = []
    for number, line in enumerate(text.splitlines(), 1):
        key = line.strip()
        if not key or key.startswith("#"):
            continue
        key = re.split(r"\s+#", key, maxsplit=1)[0].rstrip()
        if not KEY.fullmatch(key):
            raise RecipeError(f"Selection line {number}: expected one literal patch key")
        if key in result:
            raise RecipeError(f"Selection line {number}: duplicate patch {key}")
        result.append(key)
    return result


@dataclass
class Branch:
    current: object
    taken: object
    has_else: bool = False


class Recipe:
    def __init__(self, text, version):
        self.version = version
        self.variables = {"main_ver": version, "ver": version}
        self.branches = []
        self.opaque = []
        self.aliases = {}
        self.copied = set()
        self.seen = set()
        self.active_order = []
        lines = list(logical_lines(text))
        # OpenResty begins the NGINX section with ver="$main_ver" and changes
        # ver for the next bundled component. Never interpret the rest of the
        # release-building shell program as an executable script.
        starts = [index for index, (_, line) in enumerate(lines)
                  if re.fullmatch(r'ver=["\']?\$(?:main_ver|\{main_ver\})["\']?', line.strip())]
        if len(starts) != 1:
            raise RecipeError("Recipe must contain one unambiguous NGINX section: ver=\"$main_ver\"")
        start = starts[0]
        end = len(lines)
        for index in range(start + 1, len(lines)):
            if re.match(r"^ver=", lines[index][1].strip()):
                end = index
                break
        for number, line in lines[start:end]:
            try:
                self.consume(line.strip(), number)
            except (ValueError, IndexError) as error:
                if isinstance(error, RecipeError):
                    raise
                raise RecipeError(f"Recipe line {number}: {error}") from error
        if self.branches or self.opaque:
            raise RecipeError("NGINX recipe section has unclosed control flow")

    def active(self):
        result = True
        for branch in self.branches:
            result = conjunction(result, branch.current)
        if self.opaque:
            result = conjunction(result, None)
        return result

    def value(self, token):
        variable = VARIABLE.fullmatch(token)
        if variable:
            return self.variables.get(variable.group(1) or variable.group(2))
        return None if "$" in token or "`" in token else token

    def version_comparison(self, command):
        words = shlex.split(command)
        if len(words) != 3 or words[0] not in ("$root/util/ver-ge", "${root}/util/ver-ge"):
            return None
        left, right = self.value(words[1]), self.value(words[2])
        if left is None or right is None or not VERSION.fullmatch(left) or not VERSION.fullmatch(right):
            return None
        return "Y" if tuple(map(int, left.split("."))) >= tuple(map(int, right.split("."))) else "N"

    def expression(self, expression):
        expression = expression.strip()
        if expression.startswith("`") and expression.endswith("`"):
            return self.version_comparison(expression[1:-1])
        if expression.startswith("$(") and expression.endswith(")"):
            return self.version_comparison(expression[2:-1])
        words = shlex.split(expression)
        return self.value(words[0]) if len(words) == 1 else None

    def condition(self, statement):
        body = re.sub(r"^(?:if|elif)\s+", "", statement)
        body = re.sub(r";\s*then\s*(?:#.*)?$", "", body).strip()
        # Inline ver-ge expressions are recognized, never evaluated by a shell.
        unknown = False

        def substitute(match):
            nonlocal unknown
            command = match.group(1) if match.group(1) is not None else match.group(2)
            value = self.version_comparison(command)
            if value is None:
                unknown = True
                return "UNKNOWN"
            return value

        body = re.sub(r"`([^`]*)`|\$\(([^()]*)\)", substitute, body)
        if unknown:
            return None
        words = shlex.split(body)
        if len(words) == 5 and words[0] in ("[", "[[") and words[-1] in ("]", "]]"):
            left, right = self.value(words[1]), self.value(words[3])
            if left is None or right is None:
                return None
            if words[2] in ("=", "=="):
                return left == right
            if words[2] == "!=":
                return left != right
        return None

    def patch_reference(self, token, number):
        match = PATCH_PATH.fullmatch(token)
        if match is None:
            if "/patches/nginx/" in token and self.active() is not False:
                raise RecipeError(f"Recipe line {number}: unsupported NGINX patch path {token}")
            return None
        key = match.group("key")
        directory = self.value(match.group("directory"))
        version = self.value(match.group("version"))
        if directory is None or version is None:
            raise RecipeError(f"Recipe line {number}: unresolved patch version for {key}")
        return key, directory == self.version and version == self.version

    @staticmethod
    def command_head(words, number):
        if "||" in words:
            index = words.index("||")
            if words[index:] != ["||", "exit", "1"]:
                raise RecipeError(f"Recipe line {number}: unsupported command continuation")
            words = words[:index]
        if any(word in ("&&", ";", "|", "&") for word in words):
            raise RecipeError(f"Recipe line {number}: unsupported compound patch command")
        return words

    def consume(self, line, number):
        if not line or line.startswith("#"):
            return
        if re.match(r"^if\s", line):
            condition = self.condition(line)
            self.branches.append(Branch(condition, condition))
            return
        if re.match(r"^elif\s", line):
            if not self.branches or self.branches[-1].has_else:
                raise RecipeError(f"Recipe line {number}: unexpected elif")
            branch = self.branches[-1]
            condition = self.condition(line)
            branch.current = conjunction(negate(branch.taken), condition)
            branch.taken = disjunction(branch.taken, condition)
            return
        if re.fullmatch(r"else\s*(?:#.*)?", line):
            if not self.branches or self.branches[-1].has_else:
                raise RecipeError(f"Recipe line {number}: unexpected else")
            branch = self.branches[-1]
            branch.current, branch.taken, branch.has_else = negate(branch.taken), True, True
            return
        if re.fullmatch(r"fi\s*(?:#.*)?", line):
            if not self.branches:
                raise RecipeError(f"Recipe line {number}: unexpected fi")
            self.branches.pop()
            return
        if re.match(r"^(?:for|while|until|case|function)\b", line) or re.match(r"^[\w]+\s*\(\)\s*\{", line):
            self.opaque.append(number)
            return
        if re.fullmatch(r"(?:done|esac|})\s*(?:#.*)?", line):
            if self.opaque:
                self.opaque.pop()
            return
        assignment = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", line)
        if assignment:
            active = self.active()
            if active is not False:
                self.variables[assignment.group(1)] = self.expression(assignment.group(2)) if active else None
            return
        if not re.match(r"^(?:patch|cp)\s", line):
            return
        words = self.command_head(shell_words(line), number)
        if words[0] == "cp":
            positional = [word for word in words[1:] if not word.startswith("-")]
            if len(positional) != 2:
                return
            reference = self.patch_reference(positional[0], number)
            if reference:
                key, matches_version = reference
                self.copied.add(key)
                active = conjunction(self.active(), matches_version)
                if active is not False:
                    self.aliases[positional[1].removeprefix("./")] = (key, active)
            return
        if words.count("<") != 1 or words.index("<") + 2 != len(words):
            raise RecipeError(f"Recipe line {number}: expected patch input redirection")
        token = words[-1]
        reference = self.patch_reference(token, number)
        if reference is None:
            reference = self.aliases.get(token.removeprefix("./"))
        if reference is None:
            return
        key, matches_version = reference
        self.seen.add(key)
        active = conjunction(self.active(), matches_version)
        if active is None:
            raise RecipeError(f"Recipe line {number}: cannot determine whether patch {key} is active")
        if active:
            if key in self.active_order:
                raise RecipeError(f"Recipe line {number}: ambiguous repeated application of {key}")
            self.active_order.append(key)


def extra_rules(text):
    result = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        words = line.split()
        if len(words) != 3 or not KEY.fullmatch(words[0]) or words[1] not in ("before", "after"):
            raise RecipeError(f"Extra-order line {number}: expected KEY before|after ANCHOR")
        key, relation, anchor = words
        if anchor != "*" and not KEY.fullmatch(anchor):
            raise RecipeError(f"Extra-order line {number}: invalid anchor")
        if key in result:
            raise RecipeError(f"Extra-order line {number}: duplicate rule for {key}")
        result[key] = relation, anchor
    return result


def order_patches(selection, recipe_text, version, extra_text=""):
    if not VERSION.fullmatch(version):
        raise RecipeError("NGINX version must be numeric major.minor.patch")
    selected = selected_keys(selection)
    recipe = Recipe(recipe_text, version)
    extras = extra_rules(extra_text)
    before, after = {}, {}
    errors = []
    for key in selected:
        if key in recipe.active_order:
            if key in extras:
                errors.append(f"{key}: now applied by the recipe; review its obsolete extra-order rule")
            continue
        if key in recipe.seen:
            errors.append(f"{key}: recipe does not apply this patch to NGINX {version}")
            continue
        if key not in extras:
            reason = "only copied, never applied" if key in recipe.copied else "not present in recipe"
            errors.append(f"{key}: {reason}; an explicit reviewed extra-order rule is required")
            continue
        relation, anchor = extras[key]
        if anchor != "*" and anchor not in recipe.active_order:
            errors.append(f"{key}: extra-order anchor {anchor} has no active recipe application")
            continue
        bucket = before if relation == "before" else after
        bucket.setdefault(anchor, []).append(key)
    if errors:
        raise RecipeError("Cannot order the selected patches:\n  " + "\n  ".join(errors))
    result = list(before.get("*", []))
    for key in recipe.active_order:
        result.extend(before.get(key, []))
        if key in selected:
            result.append(key)
        result.extend(after.get(key, []))
    result.extend(after.get("*", []))
    if len(result) != len(selected) or set(result) != set(selected):
        raise RecipeError("Internal ordering error: selection was not preserved exactly once")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--recipe", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--extra-order", type=Path)
    args = parser.parse_args(argv)
    try:
        result = order_patches(
            args.config.read_text(), args.recipe.read_text(), args.version,
            args.extra_order.read_text() if args.extra_order else "",
        )
    except (RecipeError, OSError, UnicodeError) as error:
        print(f"Patch-order error: {error}", file=sys.stderr)
        return 1
    if result:
        print("\n".join(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
