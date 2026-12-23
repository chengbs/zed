"""Locates string literals in Rust source together with their syntactic context."""

import bisect
import re
from dataclasses import dataclass

TOKEN = re.compile(
    r"""
    (?P<line_comment>//[^\n]*)
  | (?P<block_comment>/\*)
  | (?P<raw>(?:b|c)?r(?P<hashes>\#*)")
  | (?P<bytes>b"(?:[^"\\]|\\.)*")
  | (?P<string>c?"(?:[^"\\]|\\.)*")
  | (?P<char>b?'(?:[^'\\\n]|\\(?:x[0-9a-fA-F]{2}|u\{[^}]*\}|.))')
  | (?P<lifetime>'[A-Za-z_]\w*)
  | (?P<ident>(?:r\#)?[A-Za-z_]\w*)
  | (?P<number>\d[\w]*)
  | (?P<punct>::|=>|->|==|!=|<=|>=|&&|\|\||[^\s\w])
    """,
    re.VERBOSE | re.DOTALL,
)

SIMPLE_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "0": "\0",
    "\\": "\\",
    '"': '"',
    "'": "'",
}


@dataclass
class Token:
    kind: str
    text: str
    start: int
    end: int


@dataclass
class Literal:
    value: str
    start: int
    end: int
    line: int
    # What encloses the literal, innermost first: ("call", callee, argument index),
    # ("field", struct field) or ("let", binding).
    context: list
    previous: str
    next: str
    in_test: bool
    in_attribute: bool
    # Offset of the innermost bracket around the literal.
    opening: int


def tokenize(source):
    tokens = []
    position = 0
    while position < len(source):
        match = TOKEN.search(source, position)
        if match is None:
            break
        kind = match.lastgroup if match.lastgroup != "hashes" else "raw"
        start, end = match.span()
        if kind == "block_comment":
            depth, end = 1, start + 2
            while depth:
                next_marker = re.compile(r"/\*|\*/").search(source, end)
                if next_marker is None:
                    raise ValueError("unterminated block comment")
                depth += 1 if next_marker.group() == "/*" else -1
                end = next_marker.end()
        elif match.group("raw") is not None:
            kind = "raw"
            terminator = '"' + match.group("hashes")
            end = source.index(terminator, end) + len(terminator)
        if kind not in ("line_comment", "block_comment"):
            tokens.append(Token(kind, source[start:end], start, end))
        position = end
    return tokens


def decode(literal):
    if literal.startswith("r"):
        return literal[literal.index('"') + 1 : literal.rindex('"')]
    body = literal[1:-1]
    result = []
    index = 0
    while index < len(body):
        character = body[index]
        if character != "\\":
            result.append(character)
            index += 1
            continue
        escape = body[index + 1]
        if escape == "\n":
            index += 2
            while index < len(body) and body[index] in " \t\r\n":
                index += 1
        elif escape == "x":
            result.append(chr(int(body[index + 2 : index + 4], 16)))
            index += 4
        elif escape == "u":
            closing = body.index("}", index)
            result.append(chr(int(body[index + 3 : closing].replace("_", ""), 16)))
            index = closing + 1
        else:
            result.append(SIMPLE_ESCAPES[escape])
            index += 2
    return "".join(result)


def encode(value):
    escapes = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": "\\r"}
    return '"' + "".join(escapes.get(character, character) for character in value) + '"'


def callee_before(tokens, index):
    """Returns the path or method name that ends right before `tokens[index]`."""
    index -= 1
    if index >= 0 and tokens[index].text == ">":
        depth = 0
        while index >= 0:
            if tokens[index].text == ">":
                depth += 1
            elif tokens[index].text == "<":
                depth -= 1
                if depth == 0:
                    break
            index -= 1
        index -= 1
        if index >= 0 and tokens[index].text == "::":
            index -= 1
    suffix = ""
    if index >= 0 and tokens[index].text == "!":
        suffix = "!"
        index -= 1
    if index < 0 or tokens[index].kind != "ident":
        return ""
    name = tokens[index].text
    if name in ("if", "match", "in", "return", "while", "for", "let", "else", "move"):
        return ""
    if index >= 2 and tokens[index - 1].text == "::" and tokens[index - 2].kind == "ident":
        return f"{tokens[index - 2].text}::{name}{suffix}"
    if index >= 1 and tokens[index - 1].text == ".":
        return f".{name}{suffix}"
    if index >= 1 and tokens[index - 1].text == "fn":
        return ""
    return name + suffix


def find_literals(source):
    tokens = tokenize(source)
    line_starts = [0] + [match.end() for match in re.finditer("\n", source)]
    literals = []
    # Entries are [bracket, callee, argument index, field, is_test, is_attribute, offset].
    stack = []
    test_pending = False
    for index, token in enumerate(tokens):
        text = token.text
        if token.kind == "punct" and text in "([{":
            is_attribute = text == "[" and index > 0 and (
                tokens[index - 1].text == "#"
                or (tokens[index - 1].text == "!" and tokens[index - 2].text == "#")
            )
            callee = callee_before(tokens, index) if text != "{" else ""
            if text == "[" and not callee.endswith("!"):
                callee = ""
            is_test = bool(stack and stack[-1][4])
            if text == "{" and test_pending:
                is_test, test_pending = True, False
            stack.append([text, callee, 0, "", is_test, is_attribute, token.start])
            if is_attribute:
                attribute = "".join(following.text for following in tokens[index + 1 : index + 12])
                if re.match(r"(gpui::|tokio::|perf)?test\b|cfg\((any\(|all\()?test\b", attribute):
                    test_pending = True
        elif token.kind == "punct" and text in ")]}":
            if stack:
                stack.pop()
        elif text == "," and stack:
            stack[-1][2] += 1
            stack[-1][3] = ""
        elif text == ";":
            if stack:
                stack[-1][3] = ""
            if not stack or stack[-1][0] != "[":
                test_pending = False
        elif text == ":" and index > 1 and tokens[index - 1].kind == "ident" and stack:
            if stack[-1][0] == "{" and tokens[index - 2].text in ("{", ","):
                stack[-1][3] = ("field", tokens[index - 1].text)
        elif text == "=" and index > 0 and stack:
            back = index - 1
            while back > 0 and tokens[back].text not in (";", "{", "}", "let", "const", "static", "."):
                back -= 1
            if tokens[back].text in ("let", "const", "static") and back + 1 < index:
                name = tokens[back + 1]
                if name.text == "mut":
                    name = tokens[back + 2]
                stack[-1][3] = ("let", name.text)
        elif token.kind == "string" or (token.kind == "raw" and text.startswith("r")):
            if text.startswith("c"):
                continue
            context = []
            for entry in reversed(stack):
                if entry[3]:
                    context.append(entry[3])
                if entry[1]:
                    context.append(("call", entry[1], entry[2]))
            literals.append(
                Literal(
                    value=decode(text),
                    start=token.start,
                    end=token.end,
                    line=bisect.bisect_right(line_starts, token.start),
                    context=context,
                    previous=tokens[index - 1].text if index else "",
                    next=tokens[index + 1].text if index + 1 < len(tokens) else "",
                    in_test=bool(stack and stack[-1][4]),
                    in_attribute=any(entry[5] for entry in stack),
                    opening=stack[-1][6] if stack else -1,
                )
            )
    return literals


def split_elements(source, opening):
    """Returns the span of each element in the array that starts at `opening`, and its end."""
    elements = []
    depth, start, end = 0, None, None
    for token in tokenize(source[opening:]):
        if token.text in "([{" and token.kind == "punct":
            depth += 1
            if depth == 1:
                continue
        elif token.text in ")]}" and token.kind == "punct":
            depth -= 1
        if depth == 0 or (depth == 1 and token.text == ","):
            if start is not None:
                elements.append((opening + start, opening + end))
            start = None
            if depth == 0:
                return elements, opening + token.end
            continue
        start = token.start if start is None else start
        end = token.end
    raise ValueError("unterminated array")
