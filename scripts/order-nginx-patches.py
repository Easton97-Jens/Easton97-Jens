#!/usr/bin/env python3
"""Order selected NGINX patches from a pinned OpenResty recipe, without running it.

Only the NGINX section and its version-test idioms are interpreted as data.
Unsupported control flow, ambiguous applications and unknown selections fail.
Optional extra-order data has three columns: KEY before|after ANCHOR (or *).
CLI inputs must be inside this checkout or explicitly configured WORKDIR/CI_DIR.
"""

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import sys


KEY = re.compile(r"\w[\w.-]*\Z", re.ASCII)
VERSION = re.compile(r"\d+\.\d+\.\d+\Z", re.ASCII)
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))\Z", re.ASCII)
VERSION_TOKEN = r"(?:\$\{(?:main_ver|ver)\}|\$(?:main_ver|ver)|\d+\.\d+\.\d+)"
PATCH_PATH = re.compile(
    r"(?:\$root|\$\{root\})/patches/nginx/(?P<directory>" + VERSION_TOKEN + r")/nginx-"
    r"(?P<version>" + VERSION_TOKEN + r")-(?P<key>\w[\w.-]*)\.patch\Z", re.ASCII
)
INLINE_VERSION_COMMAND = re.compile(r"`([^`]*)`|\$\(([^()]*)\)")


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
        prefix, separator, _ = key.partition("#")
        if separator and prefix[-1:].isspace():
            key = prefix.rstrip()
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

    def inline_versions(self, body):
        # Inline ver-ge expressions are recognized, never evaluated by a shell.
        pieces = []
        cursor = 0
        for match in INLINE_VERSION_COMMAND.finditer(body):
            command = match.group(1) if match.group(1) is not None else match.group(2)
            value = self.version_comparison(command)
            if value is None:
                return None
            pieces.extend((body[cursor:match.start()], value))
            cursor = match.end()
        pieces.append(body[cursor:])
        return "".join(pieces)

    def condition(self, statement):
        body = re.sub(r"^(?:if|elif)\s+", "", statement)
        body = re.sub(r";\s*then\s*(?:#.*)?$", "", body).strip()
        body = self.inline_versions(body)
        if body is None:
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

    def open_branch(self, number, keyword):
        if not self.branches or self.branches[-1].has_else:
            raise RecipeError(f"Recipe line {number}: unexpected {keyword}")
        return self.branches[-1]

    def consume_control_flow(self, line, number):
        if re.match(r"^if\s", line):
            condition = self.condition(line)
            self.branches.append(Branch(condition, condition))
            return True
        if re.match(r"^elif\s", line):
            branch = self.open_branch(number, "elif")
            condition = self.condition(line)
            branch.current = conjunction(negate(branch.taken), condition)
            branch.taken = disjunction(branch.taken, condition)
            return True
        if re.fullmatch(r"else\s*(?:#.*)?", line):
            branch = self.open_branch(number, "else")
            branch.current, branch.taken, branch.has_else = negate(branch.taken), True, True
            return True
        if re.fullmatch(r"fi\s*(?:#.*)?", line):
            if not self.branches:
                raise RecipeError(f"Recipe line {number}: unexpected fi")
            self.branches.pop()
            return True
        if re.match(r"^(?:for|while|until|case|function)\b", line) or re.match(r"^\w+\s*\(\)\s*\{", line):
            self.opaque.append(number)
            return True
        if re.fullmatch(r"(?:done|esac|})\s*(?:#.*)?", line):
            if self.opaque:
                self.opaque.pop()
            return True
        return False

    def consume_assignment(self, line):
        assignment = re.fullmatch(r"([A-Za-z_]\w*)=(.*)", line, re.ASCII)
        if assignment is None:
            return False
        active = self.active()
        if active is not False:
            self.variables[assignment.group(1)] = self.expression(assignment.group(2)) if active else None
        return True

    def consume_copy(self, words, number):
        positional = [word for word in words[1:] if not word.startswith("-")]
        if len(positional) != 2:
            return
        reference = self.patch_reference(positional[0], number)
        if reference is None:
            return
        key, matches_version = reference
        self.copied.add(key)
        active = conjunction(self.active(), matches_version)
        if active is not False:
            self.aliases[positional[1].removeprefix("./")] = (key, active)

    def consume_application(self, words, number):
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

    def consume(self, line, number):
        if not line or line.startswith("#"):
            return
        if self.consume_control_flow(line, number):
            return
        if self.consume_assignment(line):
            return
        if not re.match(r"^(?:patch|cp)\s", line):
            return
        words = self.command_head(shell_words(line), number)
        if words[0] == "cp":
            self.consume_copy(words, number)
        else:
            self.consume_application(words, number)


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


def extra_rule_error(key, recipe, extras):
    if key in recipe.active_order:
        return f"{key}: now applied by the recipe; review its obsolete extra-order rule" if key in extras else None
    if key in recipe.seen:
        return f"{key}: recipe does not apply this patch to NGINX {recipe.version}"
    if key not in extras:
        reason = "only copied, never applied" if key in recipe.copied else "not present in recipe"
        return f"{key}: {reason}; an explicit reviewed extra-order rule is required"
    _, anchor = extras[key]
    if anchor != "*" and anchor not in recipe.active_order:
        return f"{key}: extra-order anchor {anchor} has no active recipe application"
    return None


def extra_placements(selected, recipe, extras):
    before, after = {}, {}
    errors = []
    for key in selected:
        error = extra_rule_error(key, recipe, extras)
        if error:
            errors.append(error)
            continue
        if key in recipe.active_order:
            continue
        relation, anchor = extras[key]
        bucket = before if relation == "before" else after
        bucket.setdefault(anchor, []).append(key)
    if errors:
        raise RecipeError("Cannot order the selected patches:\n  " + "\n  ".join(errors))
    return before, after


def order_patches(selection, recipe_text, version, extra_text=""):
    if not VERSION.fullmatch(version):
        raise RecipeError("NGINX version must be numeric major.minor.patch")
    selected = selected_keys(selection)
    recipe = Recipe(recipe_text, version)
    before, after = extra_placements(selected, recipe, extra_rules(extra_text))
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


def permitted_input_roots():
    roots = [Path(__file__).resolve().parents[1]]
    for name in ("WORKDIR", "CI_DIR"):
        value = os.environ.get(name)
        if not value:
            continue
        root = Path(value)
        if not root.is_absolute() or root == Path("/") or ".." in root.parts:
            raise RecipeError(f"{name} must name an absolute canonical input directory")
        resolved = root.resolve(strict=True)
        if root != resolved or not resolved.is_dir():
            raise RecipeError(f"{name} must name an existing canonical input directory")
        roots.append(resolved)
    return roots


def read_input(path, roots):
    if ".." in path.parts:
        raise RecipeError(f"Input path contains parent traversal: {path}")
    resolved = path.resolve(strict=True)
    if not any(resolved.is_relative_to(root) for root in roots):
        raise RecipeError(f"Input path is outside the permitted input roots: {path}")
    if not resolved.is_file():
        raise RecipeError(f"Input must be a regular file: {path}")
    return resolved.read_text(encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--recipe", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--extra-order", type=Path)
    args = parser.parse_args(argv)
    try:
        roots = permitted_input_roots()
        result = order_patches(
            read_input(args.config, roots), read_input(args.recipe, roots), args.version,
            read_input(args.extra_order, roots) if args.extra_order else "",
        )
    except (RecipeError, OSError, UnicodeError) as error:
        print(f"Patch-order error: {error}", file=sys.stderr)
        return 1
    if result:
        print("\n".join(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
