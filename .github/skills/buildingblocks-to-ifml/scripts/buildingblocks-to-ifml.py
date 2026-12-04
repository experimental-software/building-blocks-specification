#!/usr/bin/env python3
"""Convert a Building Blocks YAML document to a PlantUML IFML diagram."""

import argparse
import json
import re
import sys
from pathlib import Path


class InputError(ValueError):
    pass


def strip_comment(text):
    quote = None
    escaped = False
    i = 0
    while i < len(text):
        char = text[i]
        if quote == '"' and char == "\\" and not escaped:
            escaped = True
            i += 1
            continue
        if char in "\"'" and not escaped:
            preceding = text[:i].rstrip()
            if quote is None and (not preceding or preceding[-1] in ":,[{-"):
                quote = char
            elif quote == char:
                if char == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        if char == "#" and quote is None and (i == 0 or text[i - 1].isspace()):
            return text[:i].rstrip()
        escaped = False
        i += 1
    return text.rstrip()


def split_mapping(text):
    quote = None
    depth = 0
    escaped = False
    for i, char in enumerate(text):
        if quote == '"' and char == "\\" and not escaped:
            escaped = True
            continue
        if char in "\"'" and not escaped:
            if quote is None:
                quote = char
            elif quote == char:
                quote = None
        elif quote is None:
            if char in "[{":
                depth += 1
            elif char in "]}":
                depth -= 1
            elif char == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1].isspace()):
                return text[:i], text[i + 1:].strip()
        escaped = False
    return None


class FlowParser:
    def __init__(self, text):
        self.text = text
        self.pos = 0

    def whitespace(self):
        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1

    def value(self, key=False):
        self.whitespace()
        if self.pos >= len(self.text):
            raise InputError("missing flow value")
        char = self.text[self.pos]
        if char in "[{":
            self.pos += 1
            result = [] if char == "[" else {}
            end = "]" if char == "[" else "}"
            self.whitespace()
            while self.pos < len(self.text) and self.text[self.pos] != end:
                if char == "[":
                    result.append(self.value())
                else:
                    k = self.value(key=True)
                    if not isinstance(k, str) or k == "<<":
                        raise InputError("unsupported flow mapping key")
                    self.whitespace()
                    if self.pos >= len(self.text) or self.text[self.pos] != ":":
                        raise InputError("expected ':' in flow mapping")
                    self.pos += 1
                    if k in result:
                        raise InputError(f"duplicate mapping key: {k}")
                    result[k] = self.value()
                self.whitespace()
                if self.pos < len(self.text) and self.text[self.pos] == ",":
                    self.pos += 1
                    self.whitespace()
                elif self.pos >= len(self.text) or self.text[self.pos] != end:
                    raise InputError("expected ',' in flow collection")
            if self.pos >= len(self.text):
                raise InputError("unclosed flow collection")
            self.pos += 1
            return result
        if char in "\"'":
            start = self.pos
            self.pos += 1
            while self.pos < len(self.text):
                if self.text[self.pos] == char:
                    if char == "'" and self.pos + 1 < len(self.text) and self.text[self.pos + 1] == "'":
                        self.pos += 2
                        continue
                    self.pos += 1
                    raw = self.text[start:self.pos]
                    if char == "'":
                        return raw[1:-1].replace("''", "'")
                    try:
                        return json.loads(raw)
                    except ValueError as exc:
                        raise InputError(f"invalid quoted string: {exc}") from exc
                if char == '"' and self.text[self.pos] == "\\":
                    self.pos += 1
                self.pos += 1
            raise InputError("unclosed quoted string")
        start = self.pos
        while self.pos < len(self.text) and self.text[self.pos] not in (",]}" + (":" if key else "")):
            self.pos += 1
        raw = self.text[start:self.pos].strip()
        if not raw:
            raise InputError("empty flow value")
        return scalar(raw)


def scalar(text):
    if text.startswith(("[", "{", '"', "'")):
        parser = FlowParser(text)
        value = parser.value()
        parser.whitespace()
        if parser.pos != len(text):
            raise InputError(f"unexpected text after value: {text}")
        return value
    if text.startswith(("&", "*", "!", "%", "`", "@")):
        raise InputError(f"unsupported YAML construct: {text}")
    if text in ("null", "Null", "NULL", "~"):
        return None
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    if re.fullmatch(r"[-+]?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", text):
        return float(text) if "." in text else int(text)
    return text


class YAMLParser:
    def __init__(self, text):
        self.lines = text.splitlines()
        self.pos = 0

    def peek(self):
        while self.pos < len(self.lines):
            raw = self.lines[self.pos]
            if "\t" in raw[:len(raw) - len(raw.lstrip())]:
                raise InputError(f"tabs in indentation on line {self.pos + 1}")
            content = strip_comment(raw.lstrip())
            if content:
                return len(raw) - len(raw.lstrip()), content
            self.pos += 1
        return None

    def block_scalar(self, indicator, parent_indent):
        if not re.fullmatch(r"[|>][+-]?", indicator):
            raise InputError(f"unsupported block scalar indicator: {indicator}")
        lines = []
        while self.pos < len(self.lines):
            raw = self.lines[self.pos]
            indent = len(raw) - len(raw.lstrip())
            if raw.strip() and indent <= parent_indent:
                break
            lines.append(raw)
            self.pos += 1
        nonblank = [len(line) - len(line.lstrip()) for line in lines if line.strip()]
        margin = min(nonblank, default=parent_indent + 1)
        parts = [line[margin:] if line.strip() else "" for line in lines]
        if indicator[0] == "|":
            result = "\n".join(parts) + ("\n" if parts else "")
        else:
            result = ""
            for i, part in enumerate(parts):
                if i:
                    previous = parts[i - 1]
                    if previous and part:
                        result += "\n" if previous.startswith(" ") or part.startswith(" ") else " "
                    elif previous or not part:
                        result += "\n"
                result += part
            if parts:
                result += "\n"
        if indicator.endswith("-"):
            result = result.rstrip("\n")
        elif not indicator.endswith("+") and result:
            result = result.rstrip("\n") + "\n"
        return result

    def flow_value(self, value):
        stack = []
        quote = None
        escaped = False
        i = 0
        while True:
            while i < len(value):
                char = value[i]
                if quote == '"' and char == "\\" and not escaped:
                    escaped = True
                    i += 1
                    continue
                if quote:
                    if char == quote and not escaped:
                        if quote == "'" and i + 1 < len(value) and value[i + 1] == "'":
                            i += 2
                            continue
                        quote = None
                elif char in "\"'":
                    preceding = value[:i].rstrip()
                    if not preceding or preceding[-1] in ":,[{":
                        quote = char
                elif char in "[{":
                    stack.append(char)
                elif char in "]}":
                    if not stack or stack.pop() != ("[" if char == "]" else "{"):
                        raise InputError("mismatched flow collection")
                escaped = False
                i += 1
            if not stack and not quote:
                return value
            item = self.peek()
            if not item:
                raise InputError("unclosed flow collection")
            value += " " + item[1]
            self.pos += 1

    def nested(self, indent):
        item = self.peek()
        if item and item[0] > indent:
            return self.block(item[0])
        return None

    def mapping_item(self, result, text, indent):
        pair = split_mapping(text)
        if not pair:
            raise InputError(f"expected mapping on line {self.pos}")
        key, value = pair
        key = scalar(key.strip())
        if not isinstance(key, str):
            raise InputError("mapping keys must be strings")
        if key == "<<":
            raise InputError("YAML merge keys are not supported")
        if key in result:
            raise InputError(f"duplicate mapping key: {key}")
        if value.startswith(("|", ">")):
            result[key] = self.block_scalar(value, indent)
        elif value:
            if value.startswith(("[", "{")):
                value = self.flow_value(value)
            if not value.startswith(("[", "{", '"', "'")):
                while (item := self.peek()) and item[0] > indent:
                    if item[1].startswith("- ") or split_mapping(item[1]):
                        raise InputError(f"invalid plain scalar continuation on line {self.pos + 1}")
                    value += " " + item[1]
                    self.pos += 1
            result[key] = scalar(value)
        else:
            item = self.peek()
            if item and (item[0] > indent or (item[0] == indent and item[1].startswith("- "))):
                result[key] = self.block(item[0])
            else:
                result[key] = None

    def block(self, indent):
        first = self.peek()
        sequence = first[1] == "-" or first[1].startswith("- ")
        result = [] if sequence else {}
        while (item := self.peek()) and item[0] == indent:
            text = item[1]
            if indent == 0 and text in ("---", "..."):
                break
            is_item = text == "-" or text.startswith("- ")
            if is_item != sequence:
                break
            self.pos += 1
            if not sequence:
                self.mapping_item(result, text, indent)
            else:
                text = text[1:].strip()
                if not text:
                    result.append(self.nested(indent))
                elif text.startswith(("|", ">")):
                    result.append(self.block_scalar(text, indent))
                elif split_mapping(text):
                    entry = {}
                    self.mapping_item(entry, text, indent + 2)
                    while (next_item := self.peek()) and next_item[0] == indent + 2 and not next_item[1].startswith("- "):
                        self.pos += 1
                        self.mapping_item(entry, next_item[1], indent + 2)
                    result.append(entry)
                else:
                    if text.startswith(("[", "{")):
                        text = self.flow_value(text)
                    result.append(scalar(text))
        return result

    def parse(self):
        item = self.peek()
        if not item:
            raise InputError("empty input")
        if item == (0, "---"):
            self.pos += 1
            item = self.peek()
            if not item:
                raise InputError("empty input")
        if item[1].startswith(("{", "[")):
            return scalar("\n".join(self.lines[self.pos:]))
        result = self.block(item[0])
        item = self.peek()
        if item == (0, "..."):
            self.pos += 1
            item = self.peek()
        if item:
            raise InputError(f"unexpected indentation or unsupported YAML on line {self.pos + 1}")
        return result


def text(value, field):
    if not isinstance(value, str) or not value:
        raise InputError(f"{field} must be a non-empty string")
    return value


def display(value):
    return (value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&#34;").replace("[", "&#91;").replace("]", "&#93;")
            .replace("\\", "&#92;").replace("\r\n", "\n").replace("\r", "\n")
            .replace("\n", "\\n"))


def upper_camel_alias(name):
    words = re.findall(r"[A-Za-z0-9]+", name.encode("ascii", "ignore").decode("ascii"))
    return "".join(word[0].upper() + word[1:].lower() for word in words) or "Component"


def convert(document):
    if not isinstance(document, dict):
        raise InputError("document must be a mapping")
    components = document.get("components")
    actions = document.get("actions", [])
    if not isinstance(components, list) or not isinstance(actions, list):
        raise InputError("components and actions must be lists")
    nodes = []

    def collect(items, action=False):
        for item in items:
            if not isinstance(item, dict):
                raise InputError("components and actions must be mappings")
            text(item.get("name"), "name")
            if "type" in item and not isinstance(item["type"], str):
                raise InputError("type must be a string")
            children = item.get("children", [])
            if not isinstance(children, list):
                raise InputError("children must be a list")
            nodes.append((item, action))
            if not action:
                collect(children)

    collect(components)
    collect(actions, True)
    ids = {}
    for item, _ in nodes:
        if "id" in item:
            identifier = text(item["id"], "id")
            if identifier in ids:
                raise InputError(f"duplicate ID: {identifier}")
            ids[identifier] = item

    aliases = {}
    used = {}
    for identifier in ids:
        alias = identifier if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", identifier) else "bb_" + identifier.encode("utf-8").hex()
        if alias in used or (alias in ids and alias != identifier):
            raise InputError(f"alias collision: {alias}")
        used[alias] = identifier
        aliases[identifier] = alias

    event_sources = set()
    edge_data = []
    for item, action in nodes:
        events = item.get("events", [])
        if not isinstance(events, list):
            raise InputError("events must be a list")
        for event in events:
            if not isinstance(event, dict):
                raise InputError("events must be mappings")
            if "target" not in event:
                continue
            target = text(event["target"], "event target")
            if target not in ids:
                continue
            if not action and "id" not in item:
                event_sources.add(id(item))
            edge_data.append((item, action, target))

    action_ids = {id(a) for a in actions}
    action_edges = {}
    pending = []
    for item, action, target in edge_data:
        target_id = id(ids[target])
        if target_id not in action_ids:
            continue
        if action:
            action_edges.setdefault(id(item), []).append(target_id)
        else:
            pending.append(target_id)
    targeted_actions = set()
    while pending:
        action_id = pending.pop()
        if action_id in targeted_actions:
            continue
        targeted_actions.add(action_id)
        pending.extend(action_edges.get(action_id, []))
    kept_actions = [a for a in actions if id(a) in targeted_actions]
    edge_data = [(item, action, target) for item, action, target in edge_data
                 if not action or id(item) in targeted_actions]

    node_aliases = {}
    for item, action in nodes:
        if "id" in item:
            node_aliases[id(item)] = aliases[item["id"]]
        elif not action and id(item) in event_sources:
            base = upper_camel_alias(item["name"])
            alias = base
            suffix = 2
            while alias in used:
                alias = f"{base}{suffix}"
                suffix += 1
            used[alias] = item
            node_aliases[id(item)] = alias

    def label(item, action=False):
        name = display(item["name"])
        if not action and "type" in item:
            return "«" + display(item["type"]) + "»" + (" " if item.get("children") else "\\n") + name
        return name

    def reference(item, action=False):
        if id(item) in node_aliases:
            return node_aliases[id(item)]
        name = label(item, action)
        return f'[{name}]' if not action and not item.get("children") else f'"{name}"'

    lines = ["@startuml IFML", "", "skinparam componentStyle rectangle", "skinparam linetype ortho", ""]

    def render(item, indent=0, action=False):
        prefix = "    " * indent
        name = label(item, action)
        alias = f' as {node_aliases[id(item)]}' if id(item) in node_aliases else ""
        if action:
            lines.append(f'{prefix}hexagon "{name}"{alias}')
        elif item.get("children"):
            lines.append(f'{prefix}component "{name}"{alias} {{')
            for child in item["children"]:
                render(child, indent + 1)
            lines.append(prefix + "}")
        else:
            lines.append(f"{prefix}[{name}]{alias}")

    for component in components:
        render(component)
    for action in kept_actions:
        render(action, action=True)
    edges = [f"{reference(item, action)} 0->> {aliases[target]}"
             for item, action, target in edge_data]
    if edges:
        lines.extend(["", *edges])
    lines.extend(["", "@enduml", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        if args.input.resolve() == args.out.resolve():
            raise InputError("input and output must be separate files")
        result = convert(YAMLParser(args.input.read_text(encoding="utf-8-sig")).parse())
        args.out.write_text(result, encoding="utf-8")
    except (OSError, UnicodeError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
