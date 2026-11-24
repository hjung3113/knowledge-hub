"""Deterministic TypeScript Fastify route extractor over git tree blobs."""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass

from ._git import TreeBlob

HTTP_VERBS = frozenset({"get", "post", "put", "patch", "delete", "head", "options"})
VALID_METHODS = frozenset({v.upper() for v in HTTP_VERBS})
REGEX_PREV_CHARS = frozenset("=([,:!&|?;{")
REGEX_PREV_WORDS = frozenset({"return", "throw", "case", "typeof", "void", "delete", "in", "of", "await", "yield", "=>"})


@dataclass(frozen=True)
class Token:
    kind: str  # IDENT, STR, TMPL, NUM, PUNCT
    value: object
    line: int
    end_line: int


def _decode_js_escapes(raw: str) -> str:
    return (
        raw.replace("\\\\", "\x00")
        .replace("\\n", "\n")
        .replace("\\r", "\r")
        .replace("\\t", "\t")
        .replace("\\'", "'")
        .replace('\\"', '"')
        .replace("\\`", "`")
        .replace("\\$", "$")
        .replace("\x00", "\\")
    )


def _scan_template(src: str, start: int, start_line: int) -> tuple[Token, int, int]:
    """Scan a backtick template literal starting right after the opening '`'."""
    parts: list[tuple[str, list[Token] | None]] = []
    buf: list[str] = []
    i = start
    n = len(src)
    line = start_line
    while i < n:
        ch = src[i]
        if ch == "`":
            if buf:
                parts.append((_decode_js_escapes("".join(buf)), None))
            return Token("TMPL", tuple(parts), start_line, line), i + 1, line
        if ch == "\\":
            if i + 1 < n:
                if src[i + 1] == "\n":
                    line += 1
                buf.append(src[i : i + 2])
                i += 2
                continue
            buf.append(ch)
            i += 1
            continue
        if ch == "$" and i + 1 < n and src[i + 1] == "{":
            if buf:
                parts.append((_decode_js_escapes("".join(buf)), None))
                buf.clear()
            expr_start = i + 2
            expr_line = line
            depth = 1
            j = expr_start
            while j < n and depth > 0:
                c = src[j]
                if c == "\n":
                    line += 1
                    j += 1
                elif c in ("'", '"'):
                    q = c
                    j += 1
                    while j < n:
                        if src[j] == "\\":
                            if j + 1 < n and src[j + 1] == "\n":
                                line += 1
                            j += 2
                        elif src[j] == q:
                            j += 1
                            break
                        else:
                            if src[j] == "\n":
                                line += 1
                            j += 1
                elif c == "`":
                    _, j, line = _scan_template(src, j + 1, line)
                elif c == "/" and j + 1 < n and src[j + 1] == "/":
                    nl = src.find("\n", j + 2)
                    j = n if nl == -1 else nl
                elif c == "/" and j + 1 < n and src[j + 1] == "*":
                    end_c = src.find("*/", j + 2)
                    stop = n if end_c == -1 else end_c + 2
                    line += src[j:stop].count("\n")
                    j = stop
                elif c == "{":
                    depth += 1
                    j += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        break
                    j += 1
                else:
                    j += 1
            expr_src = src[expr_start:j]
            parts.append(("", tokenize_ts(expr_src, base_line=expr_line)))
            i = j + 1
            continue
        if ch == "\n":
            line += 1
        buf.append(ch)
        i += 1
    if buf:
        parts.append((_decode_js_escapes("".join(buf)), None))
    return Token("TMPL", tuple(parts), start_line, line), n, line


def tokenize_ts(src: str, *, base_line: int = 1) -> list[Token]:
    """Tokenize TypeScript source while stripping comments and tracking line numbers."""
    tokens: list[Token] = []
    i = 0
    n = len(src)
    line = base_line
    while i < n:
        ch = src[i]
        if ch in " \t\r\v\f":
            i += 1
            continue
        if ch == "\n":
            line += 1
            i += 1
            continue
        # Line comment
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            nl = src.find("\n", i + 2)
            i = n if nl == -1 else nl
            continue
        # Block comment
        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            end_c = src.find("*/", i + 2)
            stop = n if end_c == -1 else end_c + 2
            line += src[i:stop].count("\n")
            i = stop
            continue
        # Regex literal heuristic
        if ch == "/" and (not tokens or tokens[-1].value in REGEX_PREV_CHARS or tokens[-1].value in REGEX_PREV_WORDS):
            j = i + 1
            in_class = False
            closed = False
            while j < n:
                c = src[j]
                if c == "\n":
                    break
                if c == "\\":
                    j += 2
                    continue
                if c == "[":
                    in_class = True
                elif c == "]" and in_class:
                    in_class = False
                elif c == "/" and not in_class:
                    j += 1
                    while j < n and src[j].isalpha():
                        j += 1
                    closed = True
                    break
                j += 1
            if closed:
                tokens.append(Token("PUNCT", src[i:j], line, line))
                i = j
                continue
        # String literal
        if ch in ("'", '"'):
            quote = ch
            start_line = line
            j = i + 1
            buf: list[str] = []
            while j < n:
                c = src[j]
                if c == "\\":
                    if j + 1 < n:
                        if src[j + 1] == "\n":
                            line += 1
                        buf.append(src[j : j + 2])
                        j += 2
                        continue
                if c == quote:
                    j += 1
                    break
                if c == "\n":
                    line += 1
                buf.append(c)
                j += 1
            tokens.append(Token("STR", _decode_js_escapes("".join(buf)), start_line, line))
            i = j
            continue
        # Template literal
        if ch == "`":
            tok, i, line = _scan_template(src, i + 1, line)
            tokens.append(tok)
            continue
        # Identifier
        if ch.isalpha() or ch in "_$":
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            tokens.append(Token("IDENT", src[i:j], line, line))
            i = j
            continue
        # Number
        if ch.isdigit():
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in "._"):
                j += 1
            tokens.append(Token("NUM", src[i:j], line, line))
            i = j
            continue
        # Multi-char operators
        if src[i : i + 3] == "...":
            tokens.append(Token("PUNCT", "...", line, line))
            i += 3
            continue
        if src[i : i + 2] == "=>":
            tokens.append(Token("PUNCT", "=>", line, line))
            i += 2
            continue
        tokens.append(Token("PUNCT", ch, line, line))
        i += 1
    return tokens


def _find_matching(tokens: list[Token], idx: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    for j in range(idx, len(tokens)):
        if tokens[j].kind == "PUNCT":
            if tokens[j].value == open_ch:
                depth += 1
            elif tokens[j].value == close_ch:
                depth -= 1
                if depth == 0:
                    return j
    return -1


def _split_top_level(tokens: list[Token], sep: str = ",") -> list[list[Token]]:
    parts: list[list[Token]] = []
    cur: list[Token] = []
    p_depth = b_depth = k_depth = 0
    for tok in tokens:
        if tok.kind == "PUNCT":
            v = tok.value
            if v == "(":
                p_depth += 1
            elif v == ")":
                p_depth -= 1
            elif v == "[":
                b_depth += 1
            elif v == "]":
                b_depth -= 1
            elif v == "{":
                k_depth += 1
            elif v == "}":
                k_depth -= 1
            elif v == sep and p_depth == 0 and b_depth == 0 and k_depth == 0:
                parts.append(cur)
                cur = []
                continue
        cur.append(tok)
    if cur:
        parts.append(cur)
    return parts


def _strip_ts_type_suffix(tokens: list[Token]) -> list[Token]:
    """Strip trailing 'as const', 'as T', 'satisfies T' from a single expression token slice."""
    out = list(tokens)
    while len(out) >= 2:
        # Look for top-level trailing 'as ...' or 'satisfies ...'
        p = b = k = 0
        split_at = None
        for idx, tok in enumerate(out):
            if tok.kind == "PUNCT":
                if tok.value == "(":
                    p += 1
                elif tok.value == ")":
                    p -= 1
                elif tok.value == "[":
                    b += 1
                elif tok.value == "]":
                    b -= 1
                elif tok.value == "{":
                    k += 1
                elif tok.value == "}":
                    k -= 1
            elif tok.kind == "IDENT" and tok.value in ("as", "satisfies") and p == 0 and b == 0 and k == 0 and idx > 0:
                split_at = idx
                break
        if split_at is None:
            break
        out = out[:split_at]
    return out


def _eval_expr(tokens: list[Token], env: dict[str, object]) -> object:
    """Evaluate a restricted static TS expression (strings, templates, arrays, objects, identifiers)."""
    expr = _strip_ts_type_suffix(tokens)
    while len(expr) >= 2 and expr[0].kind == "PUNCT" and expr[0].value == "(" and _find_matching(expr, 0, "(", ")") == len(expr) - 1:
        expr = _strip_ts_type_suffix(expr[1:-1])
    if not expr:
        return _UNRESOLVED
    if len(expr) == 1:
        tok = expr[0]
        if tok.kind == "STR":
            return tok.value
        if tok.kind == "IDENT":
            return env.get(str(tok.value), _UNRESOLVED)
        if tok.kind == "TMPL":
            chunks: list[str] = []
            for lit, sub_tokens in tok.value:  # type: ignore[attr-defined]
                if sub_tokens is None:
                    chunks.append(lit)
                else:
                    val = _eval_expr(sub_tokens, env)
                    if not isinstance(val, str):
                        return _UNRESOLVED
                    chunks.append(val)
            return "".join(chunks)
        return _UNRESOLVED

    # Member access: ident.prop
    if len(expr) == 3 and expr[0].kind == "IDENT" and expr[1].kind == "PUNCT" and expr[1].value == "." and expr[2].kind == "IDENT":
        obj = env.get(str(expr[0].value), _UNRESOLVED)
        if isinstance(obj, dict) and str(expr[2].value) in obj:
            return obj[str(expr[2].value)]
        return _UNRESOLVED

    # Array literal: [ ... ]
    if expr[0].kind == "PUNCT" and expr[0].value == "[" and _find_matching(expr, 0, "[", "]") == len(expr) - 1:
        inner = expr[1:-1]
        if not inner:
            return []
        items = []
        for elem_toks in _split_top_level(inner):
            val = _eval_expr(elem_toks, env)
            if val is _UNRESOLVED:
                return _UNRESOLVED
            items.append(val)
        return items

    # Object literal: { ... }
    if expr[0].kind == "PUNCT" and expr[0].value == "{" and _find_matching(expr, 0, "{", "}") == len(expr) - 1:
        inner = expr[1:-1]
        obj: dict[str, object] = {}
        if not inner:
            return obj
        for field_toks in _split_top_level(inner):
            if not field_toks:
                continue
            if field_toks[0].kind in ("IDENT", "STR") and len(field_toks) >= 3 and field_toks[1].kind == "PUNCT" and field_toks[1].value == ":":
                key = str(field_toks[0].value)
                val = _eval_expr(field_toks[2:], env)
                if val is not _UNRESOLVED:
                    obj[key] = val
            elif len(field_toks) == 1 and field_toks[0].kind == "IDENT":
                key = str(field_toks[0].value)
                if key in env:
                    obj[key] = env[key]
        return obj

    # String concatenation with +
    plus_parts = _split_top_level(expr, "+")
    if len(plus_parts) > 1:
        chunks = []
        for part in plus_parts:
            val = _eval_expr(part, env)
            if not isinstance(val, str):
                return _UNRESOLVED
            chunks.append(val)
        return "".join(chunks)

    return _UNRESOLVED


_UNRESOLVED = object()


def _parse_object_fields(tokens: list[Token]) -> dict[str, list[Token]]:
    """Extract top-level key -> value_tokens from inside { ... } (without outer braces)."""
    fields: dict[str, list[Token]] = {}
    for item in _split_top_level(tokens):
        if not item:
            continue
        if item[0].kind in ("IDENT", "STR") and len(item) >= 3 and item[1].kind == "PUNCT" and item[1].value == ":":
            fields[str(item[0].value)] = item[2:]
        elif len(item) == 1 and item[0].kind == "IDENT":
            fields[str(item[0].value)] = [item[0]]
    return fields


def _collect_const_bindings(tokens: list[Token], base_env: dict[str, object]) -> dict[str, object]:
    """Collect static `const NAME [: Type] = expr` bindings across a token stream."""
    env = dict(base_env)
    n = len(tokens)
    i = 0
    while i < n:
        if tokens[i].kind == "IDENT" and tokens[i].value == "const" and i + 1 < n and tokens[i + 1].kind == "IDENT":
            # Ensure this is not `for (const x of ...)`
            if i >= 2 and tokens[i - 1].kind == "PUNCT" and tokens[i - 1].value == "(" and tokens[i - 2].kind == "IDENT" and tokens[i - 2].value == "for":
                i += 1
                continue
            name = str(tokens[i + 1].value)
            eq_idx = -1
            if i + 2 < n and tokens[i + 2].kind == "PUNCT" and tokens[i + 2].value == "=":
                eq_idx = i + 2
            elif i + 2 < n and tokens[i + 2].kind == "PUNCT" and tokens[i + 2].value == ":":
                # Scan past `: Type` to `=` at depth 0
                j = i + 3
                depth_angle = depth_paren = depth_brace = depth_bracket = 0
                while j < n:
                    t = tokens[j]
                    if t.kind == "PUNCT":
                        v = t.value
                        if v == "(":
                            depth_paren += 1
                        elif v == ")":
                            depth_paren -= 1
                        elif v == "{":
                            depth_brace += 1
                        elif v == "}":
                            depth_brace -= 1
                        elif v == "[":
                            depth_bracket += 1
                        elif v == "]":
                            depth_bracket -= 1
                        elif v == "<":
                            depth_angle += 1
                        elif v == ">" and depth_angle > 0:
                            depth_angle -= 1
                        elif v == "=" and depth_paren == 0 and depth_brace == 0 and depth_bracket == 0 and depth_angle == 0:
                            eq_idx = j
                            break
                        elif v == ";" and depth_paren == 0 and depth_brace == 0 and depth_bracket == 0:
                            break
                    j += 1
            if eq_idx != -1:
                # Find end of initializer expression (';' or newline statement end at depth 0)
                k = eq_idx + 1
                dp = db = dk = 0
                while k < n:
                    t = tokens[k]
                    if t.kind == "PUNCT":
                        v = t.value
                        if v == "(":
                            dp += 1
                        elif v == ")":
                            if dp == 0:
                                break
                            dp -= 1
                        elif v == "{":
                            db += 1
                        elif v == "}":
                            if db == 0:
                                break
                            db -= 1
                        elif v == "[":
                            dk += 1
                        elif v == "]":
                            if dk == 0:
                                break
                            dk -= 1
                        elif v == ";" and dp == 0 and db == 0 and dk == 0:
                            break
                    elif dp == 0 and db == 0 and dk == 0 and k > eq_idx + 1 and t.line > tokens[k - 1].end_line:
                        # ASI check: if previous token ended a literal/ident and next starts a keyword/statement
                        if tokens[k - 1].kind in ("STR", "TMPL", "NUM") or tokens[k - 1].value in ("]", "}", ")"):
                            if t.kind == "IDENT" and t.value not in ("as", "satisfies"):
                                break
                    k += 1
                val = _eval_expr(tokens[eq_idx + 1 : k], env)
                if val is not _UNRESOLVED:
                    env[name] = val
        i += 1
    return env


def _resolve_relative_ts(base_file: str, specifier: str, blobs: dict[str, TreeBlob]) -> str | None:
    if not specifier.startswith("."):
        return None
    base_dir = posixpath.dirname(base_file)
    joined = posixpath.normpath(posixpath.join(base_dir, specifier))
    candidates = [joined]
    if joined.endswith(".js"):
        candidates.insert(0, joined[:-3] + ".ts")
        candidates.insert(1, joined[:-3] + ".tsx")
    else:
        candidates.append(joined + ".ts")
        candidates.append(posixpath.join(joined, "index.ts"))
    for cand in candidates:
        if cand in blobs:
            return cand
    return None


def _collect_exports_map(blobs: dict[str, TreeBlob]) -> dict[str, dict[str, tuple[str, str]]]:
    """Map file -> {exported_name: (defining_file, original_name)} for TS modules."""
    file_exports: dict[str, dict[str, tuple[str, str]]] = {}
    ts_paths = sorted(p for p in blobs if p.endswith(".ts") and "/__tests__/" not in p and not p.endswith(".test.ts"))
    for path in ts_paths:
        txt = blobs[path].data.decode("utf-8", errors="replace")
        exps: dict[str, tuple[str, str]] = {}
        for m in re.finditer(r"export\s+(?:async\s+)?(?:function|const)\s+(\w+)", txt):
            exps[m.group(1)] = (path, m.group(1))
        for m in re.finditer(r"export\s*\{([^}]+)\}\s*from\s*['\"]([^'\"]+)['\"]", txt):
            target = _resolve_relative_ts(path, m.group(2), blobs)
            if target:
                for item in m.group(1).split(","):
                    part = item.strip()
                    if not part:
                        continue
                    part = re.sub(r"^type\s+", "", part)
                    if " as " in part:
                        orig, alias = [x.strip() for x in part.split(" as ", 1)]
                    else:
                        orig = alias = part
                    exps[alias] = (target, orig)
        file_exports[path] = exps

    # Resolve transitive re-exports (2 hops is plenty for index.ts -> routes.ts)
    for _ in range(3):
        for path, exps in list(file_exports.items()):
            for alias, (target, orig) in list(exps.items()):
                if target in file_exports and orig in file_exports[target]:
                    exps[alias] = file_exports[target][orig]
    return file_exports


def _collect_sdk_string_constants(blobs: dict[str, TreeBlob]) -> dict[str, str]:
    """Collect exported string constants from packages/sdk/contract-schemas/src/**."""
    consts: dict[str, str] = {}
    sdk_files = sorted(
        p for p in blobs
        if p.startswith("packages/sdk/contract-schemas/src/") and p.endswith(".ts") and not p.endswith(".test.ts")
    )
    for path in sdk_files:
        txt = blobs[path].data.decode("utf-8", errors="replace")
        env = _collect_const_bindings(tokenize_ts(txt), consts)
        for k, v in env.items():
            if isinstance(v, str):
                consts[k] = v
    return consts


def _join_route_path(prefix: str, url: str) -> str:
    if not prefix:
        return url
    clean_prefix = prefix.rstrip("/")
    if url == "/":
        return clean_prefix or "/"
    if not url.startswith("/"):
        return f"{clean_prefix}/{url}"
    return f"{clean_prefix}{url}"


def _resolve_file_prefixes(
    blobs: dict[str, TreeBlob],
    file_exports: dict[str, dict[str, tuple[str, str]]],
    global_consts: dict[str, str],
) -> dict[tuple[str, str], str]:
    """Resolve plugin mount prefixes `(file, export_name) -> prefix` from `server.ts`."""
    prefixes: dict[tuple[str, str], str] = {}
    server_path = "apps/platform-api/src/server.ts"
    if server_path not in blobs:
        return prefixes

    def resolve_imports(path: str) -> dict[str, tuple[str, str]]:
        txt = blobs[path].data.decode("utf-8", errors="replace")
        imports: dict[str, tuple[str, str]] = {}
        for m in re.finditer(r"import\s*\{([^}]+)\}\s*from\s*['\"]([^'\"]+)['\"]", txt):
            target = _resolve_relative_ts(path, m.group(2), blobs)
            if not target:
                continue
            for item in m.group(1).split(","):
                part = re.sub(r"^type\s+", "", item.strip()).strip()
                if not part:
                    continue
                if " as " in part:
                    orig, alias = [x.strip() for x in part.split(" as ", 1)]
                else:
                    orig = alias = part
                resolved = file_exports.get(target, {}).get(orig, (target, orig))
                imports[alias] = resolved
        return imports

    def walk_registers(path: str, inherited_prefix: str, visited: set[tuple[str, str]]) -> None:
        if path not in blobs:
            return
        txt = blobs[path].data.decode("utf-8", errors="replace")
        toks = tokenize_ts(txt)
        env = _collect_const_bindings(toks, global_consts)
        imports = resolve_imports(path)
        for alias, (def_file, orig_name) in imports.items():
            if def_file in blobs:
                def_toks = tokenize_ts(blobs[def_file].data.decode("utf-8", errors="replace"))
                def_env = _collect_const_bindings(def_toks, global_consts)
                if orig_name in def_env:
                    env[alias] = def_env[orig_name]

        i = 0
        while i + 3 < len(toks):
            if (
                toks[i].kind == "IDENT"
                and toks[i].value in ("app", "fastify", "server")
                and toks[i + 1].kind == "PUNCT"
                and toks[i + 1].value == "."
                and toks[i + 2].kind == "IDENT"
                and toks[i + 2].value == "register"
                and toks[i + 3].kind == "PUNCT"
                and toks[i + 3].value == "("
            ):
                close = _find_matching(toks, i + 3, "(", ")")
                if close != -1:
                    args = _split_top_level(toks[i + 4 : close])
                    if args and len(args[0]) == 1 and args[0][0].kind == "IDENT":
                        plugin_alias = str(args[0][0].value)
                        mount_prefix = inherited_prefix
                        if len(args) >= 2 and args[1] and args[1][0].kind == "PUNCT" and args[1][0].value == "{":
                            obj_close = _find_matching(args[1], 0, "{", "}")
                            if obj_close != -1:
                                fields = _parse_object_fields(args[1][1:obj_close])
                                if "prefix" in fields:
                                    pval = _eval_expr(fields["prefix"], env)
                                    if isinstance(pval, str):
                                        mount_prefix = _join_route_path(inherited_prefix, pval)
                        if plugin_alias in imports:
                            target_file, target_name = imports[plugin_alias]
                            if mount_prefix:
                                prefixes[(target_file, target_name)] = mount_prefix
                            state_key = (target_file, mount_prefix)
                            if state_key not in visited:
                                visited.add(state_key)
                                walk_registers(target_file, mount_prefix, visited)
                    i = close + 1
                    continue
            i += 1

    walk_registers(server_path, "", set())
    return prefixes


def _find_exported_plugin_spans(tokens: list[Token]) -> list[tuple[str, int, int]]:
    """Return `(export_name, start_tok_idx, end_tok_idx)` for top-level exported plugins."""
    spans: list[tuple[str, int, int]] = []
    n = len(tokens)
    depth = 0
    for i, tok in enumerate(tokens):
        if tok.kind == "PUNCT":
            if tok.value == "{":
                depth += 1
            elif tok.value == "}":
                depth -= 1
        elif depth == 0 and tok.kind == "IDENT" and tok.value == "export" and i + 2 < n:
            if tokens[i + 1].kind == "IDENT" and tokens[i + 1].value == "const" and tokens[i + 2].kind == "IDENT":
                name = str(tokens[i + 2].value)
                # Find arrow body `{ ... }`
                j = i + 3
                while j < n and not (tokens[j].kind == "PUNCT" and tokens[j].value == "=>"):
                    if tokens[j].kind == "PUNCT" and tokens[j].value == ";":
                        break
                    j += 1
                if j + 1 < n and tokens[j].value == "=>" and tokens[j + 1].value == "{":
                    end_idx = _find_matching(tokens, j + 1, "{", "}")
                    if end_idx != -1:
                        spans.append((name, j + 1, end_idx))
            elif tokens[i + 1].kind == "IDENT" and tokens[i + 1].value in ("async", "function"):
                k = i + 2 if tokens[i + 1].value == "function" else i + 3
                if k < n and tokens[k].kind == "IDENT":
                    name = str(tokens[k].value)
                    j = k + 1
                    while j < n and tokens[j].value != "{":
                        j += 1
                    if j < n:
                        end_idx = _find_matching(tokens, j, "{", "}")
                        if end_idx != -1:
                            spans.append((name, j, end_idx))
    return spans


@dataclass
class _LoopContext:
    kind: str  # "single" or "pair"
    vars: tuple[str, ...]
    items: list[object]
    body_start: int
    body_end: int


@dataclass
class _HelperContext:
    name: str
    params: list[str]
    body_start: int
    body_end: int


def _statement_span_end(tokens: list[Token], start: int) -> int:
    if tokens[start].kind == "PUNCT" and tokens[start].value == "{":
        return _find_matching(tokens, start, "{", "}")
    # Single-statement body (no braces): scan until ';' or end of single call
    dp = db = dk = 0
    for j in range(start, len(tokens)):
        t = tokens[j]
        if t.kind == "PUNCT":
            if t.value == "(":
                dp += 1
            elif t.value == ")":
                dp -= 1
            elif t.value == "[":
                db += 1
            elif t.value == "]":
                db -= 1
            elif t.value == "{":
                dk += 1
            elif t.value == "}":
                dk -= 1
            elif t.value == ";" and dp == 0 and db == 0 and dk == 0:
                return j
    return len(tokens) - 1


def _find_for_loops(tokens: list[Token], env: dict[str, object]) -> list[_LoopContext]:
    loops: list[_LoopContext] = []
    i = 0
    n = len(tokens)
    while i + 4 < n:
        if tokens[i].kind == "IDENT" and tokens[i].value == "for" and tokens[i + 1].kind == "PUNCT" and tokens[i + 1].value == "(":
            close = _find_matching(tokens, i + 1, "(", ")")
            if close != -1:
                header = tokens[i + 2 : close]
                of_idx = next((idx for idx, t in enumerate(header) if t.kind == "IDENT" and t.value == "of"), -1)
                if of_idx != -1:
                    lhs = header[:of_idx]
                    rhs = header[of_idx + 1 :]
                    var_names: tuple[str, ...] = ()
                    kind = "single"
                    if len(lhs) == 2 and lhs[0].value == "const" and lhs[1].kind == "IDENT":
                        var_names = (str(lhs[1].value),)
                    elif len(lhs) >= 4 and lhs[0].value == "const" and lhs[1].value == "[":
                        kind = "pair"
                        var_names = tuple(str(t.value) for t in lhs[2:-1] if t.kind == "IDENT")
                    items = _eval_expr(rhs, env)
                    if var_names and isinstance(items, list) and close + 1 < n:
                        body_end = _statement_span_end(tokens, close + 1)
                        if body_end != -1:
                            loops.append(_LoopContext(kind, var_names, items, close + 1, body_end))
        i += 1
    return loops


def _find_arrow_helpers(tokens: list[Token]) -> list[_HelperContext]:
    helpers: list[_HelperContext] = []
    i = 0
    n = len(tokens)
    while i + 5 < n:
        if tokens[i].kind == "IDENT" and tokens[i].value == "const" and tokens[i + 1].kind == "IDENT" and tokens[i + 2].kind == "PUNCT" and tokens[i + 2].value == "=" and tokens[i + 3].kind == "PUNCT" and tokens[i + 3].value == "(":
            close = _find_matching(tokens, i + 3, "(", ")")
            if close != -1 and close + 1 < n and tokens[close + 1].kind == "PUNCT" and tokens[close + 1].value == "=>":
                params = [str(p[0].value) for p in _split_top_level(tokens[i + 4 : close]) if p and p[0].kind == "IDENT"]
                if params and close + 2 < n:
                    body_end = _statement_span_end(tokens, close + 2)
                    if body_end != -1:
                        helpers.append(_HelperContext(str(tokens[i + 1].value), params, close + 2, body_end))
        i += 1
    return helpers


def _find_helper_calls(tokens: list[Token], helper: _HelperContext, env: dict[str, object]) -> list[dict[str, object]]:
    bindings: list[dict[str, object]] = []
    i = 0
    n = len(tokens)
    while i + 1 < n:
        if not (helper.body_start <= i <= helper.body_end):
            if tokens[i].kind == "IDENT" and tokens[i].value == helper.name and tokens[i + 1].kind == "PUNCT" and tokens[i + 1].value == "(":
                close = _find_matching(tokens, i + 1, "(", ")")
                if close != -1:
                    args = _split_top_level(tokens[i + 2 : close])
                    if len(args) == len(helper.params):
                        call_env = dict(env)
                        ok = True
                        for param, arg_toks in zip(helper.params, args):
                            val = _eval_expr(arg_toks, env)
                            if val is _UNRESOLVED:
                                ok = False
                                break
                            call_env[param] = val
                        if ok:
                            bindings.append(call_env)
        i += 1
    return bindings


def _find_register_callbacks(tokens: list[Token]) -> list[tuple[str, int, int]]:
    """Find `app.register(async (param) => { ... })` blocks and return `(param, body_start, body_end)`."""
    callbacks: list[tuple[str, int, int]] = []
    n = len(tokens)
    for i in range(n - 5):
        if (
            tokens[i].kind == "IDENT"
            and tokens[i].value in ("app", "fastify", "server")
            and tokens[i + 1].kind == "PUNCT"
            and tokens[i + 1].value == "."
            and tokens[i + 2].kind == "IDENT"
            and tokens[i + 2].value == "register"
            and tokens[i + 3].kind == "PUNCT"
            and tokens[i + 3].value == "("
        ):
            close = _find_matching(tokens, i + 3, "(", ")")
            if close == -1:
                continue
            j = i + 4
            if j < close and tokens[j].kind == "IDENT" and tokens[j].value == "async":
                j += 1
            if j < close and tokens[j].kind == "PUNCT" and tokens[j].value == "(":
                pclose = _find_matching(tokens, j, "(", ")")
                if pclose != -1 and pclose + 1 < close and tokens[pclose + 1].value == "=>":
                    params = [str(p[0].value) for p in _split_top_level(tokens[j + 1 : pclose]) if p and p[0].kind == "IDENT"]
                    if params:
                        callbacks.append((params[0], pclose + 2, close))
    return callbacks


def extract_routes(blobs: dict[str, TreeBlob]) -> tuple[list[dict[str, object]], list[dict[str, object]], int]:
    """Extract Fastify route registrations from `apps/platform-api/src/modules/**`.

    Returns `(routes, unparsed, parsed_registration_count)`.
    """
    file_exports = _collect_exports_map(blobs)
    sdk_consts = _collect_sdk_string_constants(blobs)
    prefixes = _resolve_file_prefixes(blobs, file_exports, sdk_consts)

    module_files = sorted(
        p for p in blobs
        if p.startswith("apps/platform-api/src/modules/")
        and p.endswith(".ts")
        and "/__tests__/" not in p
        and not p.endswith(".test.ts")
        and not blobs[p].is_symlink
    )

    routes: list[dict[str, object]] = []
    unparsed: list[dict[str, object]] = []
    parsed_calls = 0

    for path in module_files:
        src = blobs[path].data.decode("utf-8", errors="replace")
        tokens = tokenize_ts(src)
        env = _collect_const_bindings(tokens, sdk_consts)
        loops = _find_for_loops(tokens, env)
        helpers = _find_arrow_helpers(tokens)
        callbacks = _find_register_callbacks(tokens)
        plugin_spans = _find_exported_plugin_spans(tokens)

        i = 0
        n = len(tokens)
        while i + 3 < n:
            receiver_tok = tokens[i]
            if receiver_tok.kind != "IDENT" or tokens[i + 1].kind != "PUNCT" or tokens[i + 1].value != "." or tokens[i + 2].kind != "IDENT":
                i += 1
                continue

            receiver = str(receiver_tok.value)
            method_name = str(tokens[i + 2].value)
            allowed_receivers = {"app", "fastify", "server"}
            for cb_param, cb_start, cb_end in callbacks:
                if cb_start <= i <= cb_end:
                    allowed_receivers.add(cb_param)

            if receiver not in allowed_receivers or (method_name != "route" and method_name not in HTTP_VERBS):
                i += 1
                continue

            # Skip `typeof app.post` or property references without call parens
            arg_open = i + 3
            if arg_open < n and tokens[arg_open].kind == "PUNCT" and tokens[arg_open].value == "<":
                # Skip TS generic type argument list <...>
                depth_ang = 0
                j = arg_open
                while j < n:
                    if tokens[j].kind == "PUNCT":
                        if tokens[j].value == "<":
                            depth_ang += 1
                        elif tokens[j].value == ">":
                            depth_ang -= 1
                            if depth_ang == 0:
                                arg_open = j + 1
                                break
                    j += 1
            if arg_open >= n or tokens[arg_open].kind != "PUNCT" or tokens[arg_open].value != "(":
                i += 1
                continue

            arg_close = _find_matching(tokens, arg_open, "(", ")")
            if arg_close == -1:
                i += 1
                continue

            start_line = receiver_tok.line
            end_line = tokens[arg_close].end_line
            args = _split_top_level(tokens[arg_open + 1 : arg_close])

            if method_name == "route":
                if not args or not args[0] or args[0][0].kind != "PUNCT" or args[0][0].value != "{":
                    unparsed.append({
                        "file": path,
                        "start_line": start_line,
                        "end_line": end_line,
                        "locator": f"{path}#L{start_line}-L{end_line}",
                        "reason": "app.route argument is not an object literal",
                    })
                    i = arg_close + 1
                    continue
                obj_close = _find_matching(args[0], 0, "{", "}")
                fields = _parse_object_fields(args[0][1:obj_close]) if obj_close != -1 else {}
                method_expr = fields.get("method")
                url_expr = fields.get("url")
            else:
                method_expr = [Token("STR", method_name.upper(), start_line, start_line)]
                url_expr = args[0] if args else None

            if not method_expr or not url_expr:
                unparsed.append({
                    "file": path,
                    "start_line": start_line,
                    "end_line": end_line,
                    "locator": f"{path}#L{start_line}-L{end_line}",
                    "reason": "missing method or url expression",
                })
                i = arg_close + 1
                continue

            # Determine iteration environments (for-of loops or helper call sites)
            active_envs: list[dict[str, object]] = [env]
            for loop in loops:
                if loop.body_start <= i <= loop.body_end:
                    next_envs: list[dict[str, object]] = []
                    for cur_env in active_envs:
                        for item in loop.items:
                            new_env = dict(cur_env)
                            if loop.kind == "single":
                                new_env[loop.vars[0]] = item
                            elif isinstance(item, list) and len(item) >= len(loop.vars):
                                for vname, vval in zip(loop.vars, item):
                                    new_env[vname] = vval
                            else:
                                next_envs = []
                                break
                            next_envs.append(new_env)
                    active_envs = next_envs

            for helper in helpers:
                if helper.body_start <= i <= helper.body_end:
                    call_envs = _find_helper_calls(tokens, helper, env)
                    active_envs = call_envs if call_envs else []

            prefix = ""
            for plugin_name, p_start, p_end in plugin_spans:
                if p_start <= i <= p_end:
                    prefix = prefixes.get((path, plugin_name), "")
                    break

            resolved_pairs: list[tuple[str, str]] = []
            failed = False
            for cur_env in active_envs:
                mval = _eval_expr(method_expr, cur_env)
                uval = _eval_expr(url_expr, cur_env)
                if isinstance(mval, str) and mval.upper() in VALID_METHODS and isinstance(uval, str) and uval:
                    resolved_pairs.append((mval.upper(), _join_route_path(prefix, uval)))
                else:
                    failed = True
                    break

            if not resolved_pairs or failed:
                unparsed.append({
                    "file": path,
                    "start_line": start_line,
                    "end_line": end_line,
                    "locator": f"{path}#L{start_line}-L{end_line}",
                    "reason": "could not statically resolve method or url",
                })
            else:
                parsed_calls += 1
                for http_method, full_path in resolved_pairs:
                    routes.append({
                        "method": http_method,
                        "path": full_path,
                        "file": path,
                        "start_line": start_line,
                        "end_line": end_line,
                        "locator": f"{path}#L{start_line}-L{end_line}",
                    })

            i = arg_close + 1

    routes.sort(key=lambda r: (str(r["method"]), str(r["path"]), str(r["file"]), int(r["start_line"])))
    unparsed.sort(key=lambda u: (str(u["file"]), int(u["start_line"])))
    return routes, unparsed, parsed_calls
