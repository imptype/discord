# This file was 95% AI-assisted (See the `AI_DISCLOSURE.md` file for more information).
"""
format.py - Custom formatter for this repo.

Step 1. Runs `ruff check` according to `pyproject.toml` on `.py` and `.pyi` files:
1. Check for outdated syntax, like Union[int, str] vs int | str.
2. Check for likely bugs and bad patterns (flake8-bugbear), like mutable default arguments.

Step 2. Applies this code styling on `.py` files:
1. Enforce single quotes. (Skips multiline strings and nested quotes.)
2. Removes trailing commas before ) ] }. (Skips one item tuples, etc.)
3. Enforce a space before and after operators like =. (Skips unary -x and *args syntax.)
4. Enforce 2-space indents. 
5. Enforce import order (see below).
6. Enforce this method order: __init__, normal methods, dunder methods.
7. Enforce whitespace rules (see below).
8. Enforce at most 1 blank line in a row. (Skips strings.)

Step 3. Report bad names in `.py` files (expects you to fix them manually):
1. Classes and type aliases must start with a capital letter (PascalCase).
2. Functions and variable names are snake_case, with each "part" all lower_CASE or UPPER_case.
- For the above, skip Enums members, TYPE_CHECKING blocks, files or folders in the NAMING_SKIP set, and
  lines with `# naming: ignore` opt-out comment.

Step 4. Applies this code styling on `.toml` files:
1. Enforce 2-space indents.
2. Enforce single quotes (where safe).
3. Removes trailing commas before ] }.

Step 5. Apply whitespace rules on text files (.md, .toml, .lock, .env, .yml, .yaml, .gitignore, LICENSE).

Import order rules for `.py` and `.pyi` files (top-level imports only):
1. __future__, then standard library, then third party, then local.
2. "import x" before "from x import y".
3. Furthest first: ...x, then ..x, then .x, then absolute.
4. Then by module name, shortest first, then alphabetical.
5. Then by line length, shortest first, then alphabetical.
6. Names on one line are ordered by class, function, then constant, each alphabetical.
7. Lazy imports are their own block after non-lazy imports, with 1 blank line in between.
   - Also converts imports to lazy where possible and is safe (excludes in LAZY_SKIP).
8. A comment line between imports leaves that block unsorted (treated as a new block).
9. For `__init__.py` imports, over 120 characters gets the "hanging-indent" style.

Whitespace rules:
1. Enforce LF instead of CRLF newline character.
1. Enforce ending with 1 newline.
3. Removes trailing spaces on lines. (Skips .md files and multiline Python strings.)

Usage: python scripts/format.py

Options (does not overwrite files):
  --diff        shows what would be changed.
  --check       mainly for GitHub Actions, returns 1 for problems or 0 if pass.
  --selftest    runs the built-in tests for the above rules.
"""

import os
import re
import ast
import sys
import fnmatch
import tokenize
from functools import cache, lru_cache

lazy import io
lazy import copy
lazy import shutil
lazy import keyword
lazy import sysconfig
lazy import subprocess
lazy from bisect import bisect_left, bisect_right
lazy from pathlib import Path
lazy from itertools import accumulate

INDENT = 2
LINE_WIDTH = 120
LAZY_LOCAL = {'web', 'gateway', 'ipc', 'redis', 'net'}  # the only local modules imported lazily
NAMING_IGNORE = '# naming: ignore'
NAMING_SKIP = {'cloudflare.py'}  # file names or folders skipped by the naming check (cf workers require a "Default" variable)
LAZY_SKIP = {'examples/deploy/cloudflare/'}  # file names or folders whose imports are never lazy (cf workers may run a Python without "lazy")
MODES = ('', '--check', '--diff', '--selftest')

EXCLUDE_DIRS = {'.git', '.venv', 'venv', 'node_modules', '__pycache__', '.mypy_cache', '.ruff_cache', '.venv-workers', 'python_modules'}
PYTHON_SUFFIXES = ('.py', '.pyi')
TEXT_GLOBS = ('*.md', '*.toml', '*.lock', '*.env', '*.yml', '*.yaml', '.gitignore', 'LICENSE', 'LICENSE.*')
TEXT_NAME = re.compile('|'.join(fnmatch.translate(os.path.normcase(glob)) for glob in TEXT_GLOBS))

SKIP_TYPES = {
  tokenize.COMMENT,
  tokenize.DEDENT,
  tokenize.ENCODING,
  tokenize.ENDMARKER,
  tokenize.INDENT,
  tokenize.NEWLINE,
  tokenize.NL
}
STR_STARTS = {getattr(tokenize, n) for n in ('FSTRING_START', 'TSTRING_START') if hasattr(tokenize, n)}
STR_ENDS = {getattr(tokenize, n) for n in ('FSTRING_END', 'TSTRING_END') if hasattr(tokenize, n)}

# Operators that always get a space on both sides.
ALWAYS_SPACED = {
  '=', '+=', '-=', '*=', '/=', '//=', '%=', '**=', '@=', '<<=', '>>=', '&=', '|=', '^=',
  ':=', '->', '<', '>', '<=', '>=', '==', '!='
}
# Operators spaced only when used as binary operators (not unary or *args).
BINARY_OPS = {'+', '-', '*', '/', '//', '%', '**', '@', '<<', '>>', '&', '|', '^'}
# Operators that hug the next token when not binary (-x, *args, **kw, ~x, @decorator).
HUG_AFTER = {'+', '-', '*', '**', '~', '@'}
OPENERS = {'(', '[', '{'}
CLOSERS = {')', ']', '}'}

# --- helpers ---

# Every pass is handed the text the previous pass returned, which is usually the very same text
# (a formatted file changes nothing), so whatever only depends on the text is worked out once and
# shared. The results are shared too, so nothing may modify them.
@lru_cache(maxsize = 1)
def tokens_of(src):
  return tuple(tokenize.generate_tokens(io.StringIO(src).readline))

@lru_cache(maxsize = 1)
def source_lines(src):
  return tuple(io.StringIO(src).readlines())

@lru_cache(maxsize = 1)
def parse(src):
  return ast.parse(src)

@lru_cache(maxsize = 1)
def line_starts(src):
  return (0, *accumulate(map(len, source_lines(src))))

def offset(starts, pos):
  return starts[pos[0] - 1] + pos[1]

def splice(src, edits):
  if not edits:
    return src
  parts = []
  done = 0
  for begin, end, text in sorted(edits):
    parts.append(src[done:begin])
    parts.append(text)
    done = end
  parts.append(src[done:])
  return ''.join(parts)

def width(line):
  body = line.lstrip(' \t')
  return len(line[: len(line) - len(body)].expandtabs(8))

@lru_cache(maxsize = 1)
def string_rows(src):
  """Rows that start inside a string, and rows that end inside one."""
  begins_in = set()
  ends_in = set()
  stack = []
  for tok in tokens_of(src):
    if tok.type in STR_STARTS:
      stack.append(tok.start[0])
    elif tok.type in STR_ENDS:
      first = stack.pop()
      begins_in.update(range(first + 1, tok.end[0] + 1))
      ends_in.update(range(first, tok.end[0]))
    elif tok.type == tokenize.STRING:
      begins_in.update(range(tok.start[0] + 1, tok.end[0] + 1))
      ends_in.update(range(tok.start[0], tok.end[0]))
  return frozenset(begins_in), frozenset(ends_in)

# --- skip lists ---

def is_skipped(path, skip):
  """True if path matches an entry of skip: a file name (cloudflare.py), a folder name, or a path
  from the repo root (examples/deploy/cloudflare/, or a single file). A trailing / is optional."""
  wrapped = '/' + Path(path).as_posix().removeprefix('./').strip('/') + '/'
  for entry in skip:
    name = entry.replace('\\', '/').removeprefix('./').strip('/')
    if not name:
      continue
    name = '/' + name + '/'
    if '/' in name[1:-1]:  # a path is anchored at the repo root
      if wrapped.startswith(name):
        return True
    elif name in wrapped:  # a bare file or folder name matches anywhere
      return True
  return False

# --- pass: quotes ---

def requote(text, strict):
  """Return the string literal using single quotes, or None to leave it alone."""
  stripped = text.lstrip('rRbBuUfFtT')
  prefix = text[: len(text) - len(stripped)]
  if not stripped.startswith('"') or stripped.startswith('"""'):
    return None
  body = stripped[1:-1]
  if "'" in body:
    return None
  if strict and ('\\' in body or '"' in body):
    return None
  if '\\"' in body:
    if 'r' in prefix.lower():
      return None
    body = body.replace('\\"', '"')
  return prefix + "'" + body + "'"

def quote_edit(src, starts, first, last):
  begin = offset(starts, first.start)
  end = offset(starts, last.end)
  text = src[begin:end]
  new = requote(text, first is not last)
  if new is None or new == text:
    return []
  return [(begin, end, new)]

def fix_quotes(src):
  starts = line_starts(src)
  edits = []
  depth = 0
  first = None
  double = False  # whether the outermost f-string opened with a double quote
  for tok in tokens_of(src):
    kind = tok.type
    if kind == tokenize.STRING:
      if depth == 0 and '"' in tok.string[:3]:  # only a double quote right after the prefix can change
        edits += quote_edit(src, starts, tok, tok)
    elif kind in STR_STARTS:
      if depth == 0:
        first = tok
        double = '"' in tok.string[:3]
      depth += 1
    elif kind in STR_ENDS:
      depth -= 1
      if depth == 0 and double:
        edits += quote_edit(src, starts, first, tok)
  return splice(src, edits)

# --- pass: operator and comma spacing ---

def operand_end(tok):
  """True if tok can end an operand, so a following +, -, * is binary."""
  if tok is None:
    return False
  if tok.type in (tokenize.NUMBER, tokenize.STRING) or tok.type in STR_ENDS:
    return True
  if tok.type == tokenize.NAME:
    return not keyword.iskeyword(tok.string) or tok.string in ('True', 'False', 'None')
  return tok.type == tokenize.OP and tok.string in (CLOSERS | {'...'})

def wants(tok, prev):
  """(space before, space after) wanted around tok. None means leave alone."""
  if tok.type != tokenize.OP:
    return None, None
  text = tok.string
  if text == ',':
    return '', ' '
  if text in ALWAYS_SPACED:
    return ' ', ' '
  if text in BINARY_OPS and operand_end(prev):
    return ' ', ' '
  if text in HUG_AFTER and not (prev is not None and prev.string == 'except'):
    return None, ''
  return None, None

def gap(prev, prev_after, cur, cur_before):
  """Wanted whitespace between two adjacent tokens: ' ', '' or None (leave alone)."""
  if prev.string == ',' and cur.string in CLOSERS:
    return None
  if prev_after == '':
    return ''
  if cur_before == '':
    return ''
  if ' ' in (prev_after, cur_before):
    return ' '
  return None

def fix_spacing(src):
  starts = line_starts(src)
  edits = []
  prev = None
  prev_after = None
  adjacent = False
  depth = 0
  for tok in tokens_of(src):
    kind = tok.type
    if kind == tokenize.NEWLINE:
      prev = None
      adjacent = False
      continue
    if kind in SKIP_TYPES:
      adjacent = False
      continue
    if kind in STR_STARTS:
      depth += 1
      if depth > 1:
        adjacent = False
        continue
    elif kind in STR_ENDS:
      depth -= 1
      if depth > 0:
        adjacent = False
        continue
    elif depth > 0:
      adjacent = False
      continue
    if kind == tokenize.OP:
      before, after = wants(tok, prev)
    else:
      before = after = None
    # gap() has nothing to say unless one of the two tokens wants a say in the spacing
    if prev is not None and adjacent and (before is not None or prev_after is not None) and prev.end[0] == tok.start[0]:
      want = gap(prev, prev_after, tok, before)
      if want is not None:
        begin = offset(starts, prev.end)
        end = offset(starts, tok.start)
        current = src[begin:end]
        if current.strip(' \t') == '' and current != want:
          edits.append((begin, end, want))
    prev = tok
    prev_after = after
    adjacent = True
  return splice(src, edits)

# --- pass: trailing commas ---

NO_TUPLE_KEYWORDS = {'import', 'with'}

def fix_trailing_commas(src):
  """Remove a comma that sits right before a closing bracket, unless removing
  it would change the meaning: the sole comma in a parenthesized single-element
  tuple, or in a single-element tuple subscript (a[1,])."""
  starts = line_starts(src)
  stack: list[dict] = []
  prev = None
  str_depth = 0
  edits = []
  for tok in tokens_of(src):
    kind = tok.type
    if kind in STR_STARTS:
      if str_depth == 0 and stack:
        stack[-1]['last_comma'] = None
      str_depth += 1
      prev = tok
      continue
    if kind in STR_ENDS:
      str_depth -= 1
      prev = tok
      continue
    if str_depth > 0:
      continue
    if kind == tokenize.NEWLINE:
      prev = None  # a new statement starts, so a bracket at its start is no call or subscript: (a,) = f()
      continue
    if kind in SKIP_TYPES:
      continue
    if kind == tokenize.OP and tok.string in OPENERS:
      callable_before = prev is not None and (
        (prev.type == tokenize.NAME and not keyword.iskeyword(prev.string)) or
        (prev.type == tokenize.OP and prev.string in CLOSERS) or
        prev.type == tokenize.STRING or prev.type in STR_ENDS
      )
      list_keyword_before = (
        prev is not None and prev.type == tokenize.NAME and
        keyword.iskeyword(prev.string) and prev.string in NO_TUPLE_KEYWORDS
      )
      if stack:
        stack[-1]['last_comma'] = None
      stack.append({
        'bracket': tok.string,
        'tuple_like': tok.string == '(' and not callable_before and not list_keyword_before,
        'subscript': tok.string == '[' and callable_before,
        'commas': 0,
        'last_comma': None
      })
      prev = tok
      continue
    if kind == tokenize.OP and tok.string in CLOSERS and stack:
      frame = stack.pop()
      keep = frame['last_comma'] is not None and frame['commas'] == 1 and (frame['tuple_like'] or frame['subscript'])
      if frame['last_comma'] is not None and not keep:
        comma = frame['last_comma']
        begin = offset(starts, comma.start)
        comma_end = offset(starts, comma.end)
        closer_start = offset(starts, tok.start)
        gap_text = src[comma_end:closer_start]
        end = closer_start if '\n' not in gap_text else comma_end
        edits.append((begin, end, ''))
      if stack:
        stack[-1]['last_comma'] = None
      prev = tok
      continue
    if kind == tokenize.OP and tok.string == ',' and stack:
      stack[-1]['commas'] += 1
      stack[-1]['last_comma'] = tok
      prev = tok
      continue
    if stack:
      stack[-1]['last_comma'] = None
    prev = tok
  return splice(src, edits)

# --- pass: indentation ---

NO_ROW = SKIP_TYPES - {tokenize.COMMENT}

def statements(tokens, lines):
  """List of (first_row, last_row, old_indent, new_indent) for every logical line."""
  found = []
  depth = 0
  current = None
  for tok in tokens:
    if tok.type == tokenize.INDENT:
      depth += 1
    elif tok.type == tokenize.DEDENT:
      depth -= 1
    elif tok.type == tokenize.NEWLINE:
      if current is not None:
        found.append((*current, tok.end[0]))
        current = None
    elif tok.type not in SKIP_TYPES and current is None:
      row = tok.start[0]
      current = (row, width(lines[row - 1]), depth * INDENT)
  return [(first, last, old, new) for first, old, new, last in found]

def comment_indent(row, old, stmts):
  """New indent for a comment-only line, based on the statements around it."""
  # stmts is in file order, so the statements above and below the row are found by bisecting
  above = bisect_left(stmts, row, key = lambda stmt: stmt[1])  # how many end before this row
  below = bisect_right(stmts, row, key = lambda stmt: stmt[0])  # first one that starts after it
  prev = stmts[above - 1] if above else None
  nxt = stmts[below] if below < len(stmts) else None
  for stmt in (nxt, prev):
    if stmt is not None and stmt[2] == old:
      return stmt[3]
  stmt = nxt or prev
  if stmt is None:
    return old
  return max(0, old + stmt[3] - stmt[2])

def ends_line(tokens, i):
  """True if the bracket at tokens[i] is the last thing on its line (a hanging bracket)."""
  after = tokens[i + 1].type if i + 1 < len(tokens) else None
  if after == tokenize.COMMENT and i + 2 < len(tokens):
    after = tokens[i + 2].type
  return after == tokenize.NL

def indent_targets(tokens, lines, stmts, begins_in):
  """New indent for the first token of each row. Returns (targets, covered_rows).
  Inside a hanging bracket (one that ends its line) contents go one INDENT in from the row
  holding the bracket, and a closing bracket goes back to that row. Any other continuation
  line keeps its alignment and is just shifted along with its statement."""
  starts = {first: (last, old, new) for first, last, old, new in stmts}
  covered = set()
  targets = {}
  shifts = {}
  stack = []
  depth = 0
  done = 0
  delta = 0
  for i, tok in enumerate(tokens):
    kind = tok.type
    if kind in STR_ENDS:
      depth -= 1
      continue
    if depth > 0:
      if kind in STR_STARTS:
        depth += 1
      continue
    row = tok.start[0]
    if row > done and kind not in NO_ROW and row not in begins_in:
      done = row
      line = lines[row - 1]
      target = None
      if row in starts:
        last, old, new = starts[row]
        covered.update(range(row, last + 1))
        delta = new - old
        stack = []
        target = new
      elif row in covered:
        if not stack:
          target = max(0, width(line) + delta)
        else:
          base, hanging, moved = stack[-1]
          if hanging:
            closing = kind == tokenize.OP and tok.string in CLOSERS
            target = base if closing else base + INDENT
          else:
            target = max(0, width(line) + moved)
      if target is not None:
        targets[row] = target
        shifts[row] = target - width(line)
    if kind == tokenize.OP and tok.string in OPENERS:
      base = targets.get(row, width(lines[row - 1]))
      stack.append((base, ends_line(tokens, i), shifts.get(row, delta)))
    elif kind == tokenize.OP and tok.string in CLOSERS and stack:
      stack.pop()
    if kind in STR_STARTS:
      depth += 1
  return targets, covered

def fix_indent(src):
  tokens = tokens_of(src)
  lines = source_lines(src)
  begins_in, _ = string_rows(src)
  stmts = statements(tokens, lines)
  targets, covered = indent_targets(tokens, lines, stmts, begins_in)
  out = list(lines)
  for row, target in targets.items():
    out[row - 1] = ' ' * target + lines[row - 1].lstrip(' \t')
  for row, line in enumerate(lines, 1):
    if row in covered or row in begins_in:
      continue
    body = line.lstrip(' \t')
    if body.startswith('#'):
      out[row - 1] = ' ' * comment_indent(row, width(line), stmts) + body
  return ''.join(out)

# --- pass: import order ---

@cache
def is_local(top):
  return Path(top).is_dir() or Path(top + '.py').is_file()

def import_group(node):
  """0 = __future__, 1 = system libs, 2 = 3rd party libs, 3 = local files."""
  if isinstance(node, ast.ImportFrom):
    if node.level:
      return 3
    top = (node.module or '').split('.')[0]
  else:
    top = node.names[0].name.split('.')[0]
  if top == '__future__':
    return 0
  if top in sys.stdlib_module_names:
    return 1
  if top and is_local(top):
    return 3
  return 2

def length_key(text):
  """Shortest first, then alphabetical."""
  return len(text), text.lower(), text

def name_kind(name):
  """0 = class (PascalCase), 1 = func (lowercase/mixed), 2 = variable (ALL_CAPS constant)."""
  bare = name.lstrip('_') or name
  if bare.isupper():
    return 2
  if bare[:1].isupper():
    return 0
  return 1

def import_source(node):
  """The module a 'from' import comes from, without the leading dots (abc for '..abc'). Plain
  'import x' has none, so they all tie here and fall through to the line length rule."""
  if isinstance(node, ast.ImportFrom):
    return node.module or ''
  return ''

def import_distance(node):
  """Furthest away first: ... (-3) before .. (-2) before . (-1) before absolute (0)."""
  return -getattr(node, 'level', 0)

def import_lines(node, lines):
  """Source lines of an import, and the text it is sorted by. A simple one-line 'from' import
  also gets its names sorted. The tree is shared, so the node is copied rather than changed."""
  chunk = lines[node.lineno - 1 : node.end_lineno]
  simple = len(chunk) == 1 and not any(mark in chunk[0] for mark in '#(;')
  if isinstance(node, ast.ImportFrom) and simple:
    names = sorted(node.names, key = lambda alias: (name_kind(alias.name), alias.name.lower(), alias.name))
    text = ast.unparse(copy.replace(node, names = names))
    return [text + '\n'], text
  return chunk, ast.unparse(node)

def import_runs(tree):
  """Lists of consecutive top-level import statements."""
  runs = [[]]
  for node in tree.body:
    if isinstance(node, (ast.Import, ast.ImportFrom)):
      runs[-1].append(node)
    elif runs[-1]:
      runs.append([])
  return [run for run in runs if run]

def fix_imports(src):
  lines = list(source_lines(src))
  if lines and not lines[-1].endswith('\n'):
    lines[-1] += '\n'
  edits = []
  for run in import_runs(parse(src)):
    first = run[0].lineno
    last = run[-1].end_lineno
    inside = {row for node in run for row in range(node.lineno, node.end_lineno + 1)}
    stray = any(row not in inside and lines[row - 1].strip() for row in range(first, last + 1))
    shared = any(a.end_lineno >= b.lineno for a, b in zip(run, run[1:], strict = False))
    if stray or shared:
      continue
    items = []
    for node in run:
      chunk, text = import_lines(node, lines)
      is_from = isinstance(node, ast.ImportFrom)
      # item = (group, is_from, distance, source len, source lower, source, line len, line lower, line, chunk)
      items.append((import_group(node), is_from, import_distance(node), *length_key(import_source(node)), *length_key(text), chunk))
    items.sort(key = lambda item: item[:9])
    eager = [line for item in items if not item[9][0].startswith('lazy ') for line in item[9]]
    deferred = [line for item in items if item[9][0].startswith('lazy ') for line in item[9]]
    new = [*eager, '\n', *deferred] if eager and deferred else eager + deferred
    after = lines[last:]
    blanks = 0
    while blanks < len(after) and not after[blanks].strip():
      blanks += 1
    if blanks < len(after):
      new.append('\n')
      last += blanks
    edits.append((first, last, new))
  for first, last, new in sorted(edits, reverse = True):
    lines[first - 1 : last] = new
  return ''.join(lines)

# --- pass: lazy imports ---

def import_time_names(tree):
  """Names that are looked up while the module is being imported. Function bodies, annotations,
  type aliases and TYPE_CHECKING blocks don't run then."""
  found = set()
  todo = list(tree.body)
  while todo:
    node = todo.pop()
    if isinstance(node, ast.Name):
      found.add(node.id)
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
      todo += [*node.decorator_list, *node.args.defaults, *filter(None, node.args.kw_defaults)]
    elif isinstance(node, ast.Lambda):
      todo += [*node.args.defaults, *filter(None, node.args.kw_defaults)]
    elif isinstance(node, ast.ClassDef):
      todo += [*node.decorator_list, *node.bases, *node.keywords, *node.body]
    elif isinstance(node, ast.AnnAssign):
      todo += filter(None, (node.target, node.value))
    elif isinstance(node, ast.If) and ast.unparse(node.test).endswith('TYPE_CHECKING'):
      todo += node.orelse
    elif not isinstance(node, ast.TypeAlias):
      todo += ast.iter_child_nodes(node)
  return found

def can_be_lazy(node):
  """Standard library and third party imports, plus the local modules in LAZY_LOCAL."""
  if any(alias.name == '*' for alias in node.names):
    return False
  group = import_group(node)
  if group == 3:
    module = getattr(node, 'module', None) or ''
    return bool(LAZY_LOCAL.intersection(module.split('.')))
  return group != 0

def split_mixed_imports(src):
  """Split a "from" import when only some of its names are needed at import time."""
  tree = parse(src)
  used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
  early = import_time_names(tree)
  starts = line_starts(src)
  edits = []
  for node in tree.body:
    if not isinstance(node, ast.ImportFrom) or node.col_offset or not can_be_lazy(node):
      continue
    begin, end = starts[node.lineno - 1], starts[node.end_lineno]
    if '#' in src[begin:end] or ';' in src[begin:end]:
      continue
    eager = [a for a in node.names if (a.asname or a.name) in early]
    rest = [a for a in node.names if (a.asname or a.name) not in early]
    if not eager or not rest:
      continue
    if import_group(node) != 3 and not any((a.asname or a.name) in used for a in rest):
      continue
    text = ''.join(ast.unparse(copy.replace(node, names = names, is_lazy = False)) + '\n' for names in (eager, rest))
    edits.append((begin, end, text))
  return splice(src, edits)

def fix_lazy_imports(src):
  """Add or remove "lazy" on top-level imports. Nothing needed at import time is lazy. LAZY_LOCAL
  modules are lazy even when only re-exported, other unused names stay eager (side effects)."""
  src = split_mixed_imports(src)
  tree = parse(src)
  used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
  early = import_time_names(tree)
  starts = line_starts(src)
  edits = []
  for node in tree.body:
    if not isinstance(node, (ast.Import, ast.ImportFrom)) or node.col_offset:
      continue
    names = {alias.asname or alias.name.split('.')[0] for alias in node.names}
    wanted = can_be_lazy(node) and not names & early and (import_group(node) == 3 or bool(names & used))
    if wanted == bool(node.is_lazy):
      continue
    begin = starts[node.lineno - 1]
    if wanted:
      edits.append((begin, begin, 'lazy '))
    else:
      prefix = re.match(r'lazy\s+', src[begin:])
      assert prefix  # this branch is only reached for lazy imports
      edits.append((begin, begin + prefix.end(), ''))
  return splice(src, edits)

def fix_eager_imports(src):
  """Remove "lazy" from every top-level import (used for files in LAZY_SKIP)."""
  starts = line_starts(src)
  edits = []
  for node in parse(src).body:
    if isinstance(node, (ast.Import, ast.ImportFrom)) and node.is_lazy and not node.col_offset:
      begin = starts[node.lineno - 1]
      prefix = re.match(r'lazy\s+', src[begin:])
      assert prefix  # only lazy imports get here
      edits.append((begin, begin + prefix.end(), ''))
  return splice(src, edits)

# --- pass: hanging imports (__init__.py only) ---

def fix_hanging_imports(src):
  '''"from" imports longer than LINE_WIDTH get a hanging indent, shorter ones go on one line.'''
  lines = list(source_lines(src))
  nodes = [node for node in ast.walk(parse(src)) if isinstance(node, ast.ImportFrom)]
  for node in sorted(nodes, key = lambda node: node.lineno, reverse = True):
    chunk = ''.join(lines[node.lineno - 1 : node.end_lineno])
    if '#' in chunk or ';' in chunk or not chunk.lstrip().startswith(('from ', 'lazy from ')):
      continue
    indent = chunk[: len(chunk) - len(chunk.lstrip())]
    names = sorted(node.names, key = lambda a: (name_kind(a.name), a.name.lower(), a.name))
    text = ast.unparse(copy.replace(node, names = names))
    if len(indent + text) > LINE_WIDTH:
      rows = []
      for alias in names:
        name = f'{alias.name} as {alias.asname}' if alias.asname else alias.name
        if rows and len(rows[-1]) + len(name) + 3 <= LINE_WIDTH:  # 3 = ', ' plus the end comma
          rows[-1] += ', ' + name
        else:
          rows.append(indent + ' ' * INDENT + name)
      head = text.split(' import ')[0]
      text = head + ' import (\n' + ',\n'.join(rows) + '\n' + indent + ')'
    lines[node.lineno - 1 : node.end_lineno] = [indent + text + '\n']
  return ''.join(lines)

# --- pass: method order ---

METHOD_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)

def method_group(name):
  """0 = __init__, 1 = normal methods, 2 = dunder methods."""
  if name == '__init__':
    return 0
  if name.startswith('__') and name.endswith('__'):
    return 2
  return 1

def sorted_methods(body):
  """Indexes of the methods in a class body, and those methods in wanted order (stable)."""
  slots = [i for i, node in enumerate(body) if isinstance(node, METHOD_NODES)]
  return slots, sorted((body[i] for i in slots), key = lambda node: method_group(node.name))

def method_start(node, lines, floor):
  """First row of a method: its decorators plus any same-indent comment lines right above."""
  row = min([node.lineno, *(deco.lineno for deco in node.decorator_list)])
  while row - 1 > floor:
    above = lines[row - 2]
    if not above.lstrip().startswith('#') or width(above) != node.col_offset:
      break
    row -= 1
  return row

def reorder_once(text):
  """One round of reordering. Returns the new text, or None if nothing changed."""
  lines = list(source_lines(text))
  if lines and not lines[-1].endswith('\n'):
    lines[-1] += '\n'
  edits = []
  spans = []
  for cls in ast.walk(parse(text)):
    if not isinstance(cls, ast.ClassDef):
      continue
    slots, methods = sorted_methods(cls.body)
    if len(slots) < 2 or slots != list(range(slots[0], slots[0] + len(slots))):
      continue  # nothing to sort, or other statements sit between the methods
    if all(cls.body[i] is node for i, node in zip(slots, methods, strict = True)):
      continue
    floor = cls.body[slots[0] - 1].end_lineno if slots[0] else cls.lineno
    blocks = {}
    for i in slots:
      node = cls.body[i]
      blocks[id(node)] = (method_start(node, lines, floor), node.end_lineno)
      floor = node.end_lineno
    ranges = [blocks[id(cls.body[i])] for i in slots]
    if any(a[1] >= b[0] for a, b in zip(ranges, ranges[1:], strict = False)):
      continue  # two methods share a line
    span = (ranges[0][0], ranges[-1][1])
    if any(span[0] <= end and begin <= span[1] for begin, end in spans):
      continue  # inside a class already changed this round, the next round gets it
    spans.append(span)
    for (begin, end), node in zip(ranges, methods, strict = True):
      first, last = blocks[id(node)]
      edits.append((begin, end, lines[first - 1 : last]))
  if not edits:
    return None
  for begin, end, new in sorted(edits, key = lambda edit: edit[0], reverse = True):
    lines[begin - 1 : end] = new
  return ''.join(lines)

def fix_method_order(src):
  """Inside each class: __init__ first, then normal methods, then dunder methods."""
  text = src
  while (new := reorder_once(text)) is not None:
    text = new
  return text

# --- pass: whitespace and blank lines (Python files) ---

def fix_whitespace(src):
  """Strip trailing spaces, collapse blank-line runs to one, end with a single newline."""
  begins_in, ends_in = string_rows(src)
  out = []
  prev_blank = False
  for row, line in enumerate(source_lines(src), 1):
    body = line.rstrip('\r\n')
    eol = '\n' if line != body else ''
    if row not in ends_in:
      body = body.rstrip(' \t')
    blank = not body.strip() and row not in begins_in and row not in ends_in
    if blank and prev_blank:
      continue
    out.append(body + eol)
    prev_blank = blank
  text = ''.join(out).rstrip()
  if not text:
    return ''
  return text + '\n'

# --- pass: newline normalization (non-Python text files) ---

def normalize_text(text, keep_trailing = False):
  text = text.replace('\r\n', '\n').replace('\r', '\n')
  if not keep_trailing:
    text = '\n'.join(line.rstrip(' \t') for line in text.split('\n'))
  stripped = text.rstrip('\n')
  return stripped + '\n' if stripped else ''

# --- pass: TOML quotes, indentation and trailing commas ---

TOML_QUOTES = ('"', "'")

def toml_scan(lines):
  """Walk TOML lines once. Returns (indents, cuts, quotes): the wanted indent for each row that
  starts outside a multiline string, the column spans to delete on each row, and the column
  spans of the double-quoted strings on each row that can become single-quoted."""
  indents = {}
  cuts = {}
  quotes = {}
  stack = []  # one slot per open bracket: (row, col) of a comma waiting for its closer, or None
  quote = None  # delimiter of the multiline string we are inside
  for row, line in enumerate(lines):
    if quote is None:
      body = line.lstrip(' \t')
      if body:
        closing = bool(stack) and body[0] in ']}'
        indents[row] = INDENT * (len(stack) - int(closing))
    col = 0
    while col < len(line):
      char = line[col]
      if quote:
        if quote[0] == '"' and char == '\\':
          col += 2
        elif line.startswith(quote, col):
          quote = None
          col += 3
        else:
          col += 1
        continue
      if char in ' \t':
        col += 1
        continue
      if char == '#':
        break
      if char == ',' and stack:
        stack[-1] = (row, col)
        col += 1
        continue
      if char in ']}' and stack:
        pending = stack.pop()
        if pending:
          pending_row, pending_col = pending
          end = col if pending_row == row else pending_col + 1
          cuts.setdefault(pending_row, []).append((pending_col, end))
        if stack:
          stack[-1] = None
        col += 1
        continue
      if stack:
        stack[-1] = None
      if char in '[{':
        stack.append(None)
        col += 1
      elif char in TOML_QUOTES:
        triple = char * 3
        if line.startswith(triple, col):
          quote = triple
          col += 3
        else:
          begin = col
          plain = True  # no escape and no ' inside, so a literal string means the same thing
          col += 1
          while col < len(line) and line[col] != char:
            if char == '"' and line[col] == '\\':
              plain = False
              col += 2
            else:
              if line[col] == "'":
                plain = False
              col += 1
          if char == '"' and plain and col < len(line):
            quotes.setdefault(row, []).append((begin, col))
          col += 1
      else:
        col += 1
  return indents, cuts, quotes

def fix_toml(text):
  """Use single quotes where that means the same thing, indent array and inline table contents
  by INDENT per bracket level (a closing bracket goes back one level, everything else starts at
  column 0) and drop commas right before a closing bracket."""
  lines = text.split('\n')
  indents, cuts, quotes = toml_scan(lines)
  for row, spans in quotes.items():
    chars = list(lines[row])  # same length before and after, so the cut columns stay valid
    for begin, end in spans:
      chars[begin] = chars[end] = "'"
    lines[row] = ''.join(chars)
  for row, spans in cuts.items():
    for begin, end in sorted(spans, reverse = True):
      lines[row] = lines[row][:begin] + lines[row][end:]
  for row, indent in indents.items():
    lines[row] = ' ' * indent + lines[row].lstrip(' \t')
  return '\n'.join(lines)

def format_text(path, text):
  text = normalize_text(text, path.suffix == '.md')
  if path.suffix == '.toml':
    text = normalize_text(fix_toml(text))  # again, since removing a comma can leave a trailing space
  return text

# --- pipeline ---

PASSES = [fix_quotes, fix_trailing_commas, fix_spacing, fix_indent, fix_lazy_imports, fix_imports, fix_method_order, fix_whitespace]
STUB_PASSES = [fix_imports]  # .pyi files: stubs.py already writes them in the right style, only the import order needs fixing

def passes_for(path):
  if path.suffix == '.pyi':
    return STUB_PASSES
  passes = PASSES
  if is_skipped(path, LAZY_SKIP):
    passes = [fix_eager_imports if step is fix_lazy_imports else step for step in passes]
  if path.name == '__init__.py':
    i = passes.index(fix_imports) + 1
    return [*passes[:i], fix_hanging_imports, *passes[i:]]
  return passes

STATEMENT_FIELDS = ('body', 'orelse', 'finalbody', 'handlers', 'cases')

def import_nodes(tree):
  """Every import statement in the tree. Statements only ever sit in these list fields, so
  there is no need to look inside the expressions."""
  todo = [tree]
  while todo:
    node = todo.pop()
    for field in STATEMENT_FIELDS:
      for child in getattr(node, field, ()):
        if isinstance(child, (ast.Import, ast.ImportFrom)):
          yield child
        else:
          todo.append(child)

def canonical(src):
  """AST dump that ignores import order and method order, so the import and method passes are
  allowed to reorder them."""
  tree = ast.parse(src)  # not parse(), this tree gets modified
  for node in import_nodes(tree):
    node.names.sort(key = ast.dump)
    node.is_lazy = 0  # the lazy pass is allowed to change this
  body = []
  run = []
  for node in [*tree.body, None]:
    if isinstance(node, ast.ImportFrom):
      run += [copy.replace(node, names = [alias]) for alias in node.names]  # one per name, so splitting is allowed
    elif isinstance(node, ast.Import):
      run.append(node)
    else:
      body += sorted(run, key = ast.dump)
      run = []
      if node is not None:
        body.append(node)
  tree.body = body
  for node in ast.walk(tree):
    if isinstance(node, ast.ClassDef):
      slots, methods = sorted_methods(node.body)
      for i, method in zip(slots, methods, strict = True):
        node.body[i] = method
  return ast.dump(tree)

def same_tree(old, new):
  try:
    return canonical(old) == canonical(new)
  except SyntaxError:
    return False

def format_source_checked(src, passes):
  """Run every Python pass, checking after each one that the tree is the same. Slow, but it
  can say which pass broke it."""
  current = src
  for step in passes:
    new = step(current)
    if new != current and not same_tree(current, new):
      return src, f'{step.__name__} changed the AST'
    current = new
  return current, None

def format_source(src, passes = None):
  """Run every Python pass (or just the given ones). Returns (new_src, error); on error the source is unchanged.
  The tree is only compared once, after the last pass. If that fails (or a pass chokes on the
  broken text an earlier one left), the checked version works out which pass is to blame."""
  try:
    parse(src)
  except SyntaxError as exc:
    return src, f'syntax error: {exc.msg}'
  passes = PASSES if passes is None else passes
  current = src
  try:
    for step in passes:
      current = step(current)
  except Exception:  # noqa: BLE001
    return format_source_checked(src, passes)
  if current == src or same_tree(src, current):
    return current, None
  return format_source_checked(src, passes)

# --- naming checks ---

@cache
def ok_name(name):
  """Every _-separated part must be all uppercase or all lowercase."""
  return all(part == part.upper() or part == part.lower() for part in name.split('_'))

NAMED_NODES = {
  ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.arg, ast.Name,
  ast.Attribute, ast.ExceptHandler, ast.MatchAs, ast.MatchStar, ast.TypeAlias
}

ENUM_BASES = ('Enum', 'Flag')  # endswith, so IntEnum, StrEnum, ReprEnum, IntFlag... match too

def is_enum(node):
  for base in node.bases:
    name = base.id if isinstance(base, ast.Name) else base.attr if isinstance(base, ast.Attribute) else ''
    if name.endswith(ENUM_BASES):
      return True
  return False

def enum_members(node):
  """Name nodes of the members defined directly in an enum class body."""
  for stmt in node.body:
    if isinstance(stmt, ast.Assign):
      yield from (target for target in stmt.targets if isinstance(target, ast.Name))
    elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
      yield stmt.target

def type_checking_rows(tree):
  """Rows inside an 'if TYPE_CHECKING:' statement, its else branch included. Names there often
  have to mirror a real class that lives somewhere else, so their style is not ours to enforce."""
  rows = set()
  for node in ast.walk(tree):
    if isinstance(node, ast.If):
      test = node.test
      name = test.id if isinstance(test, ast.Name) else test.attr if isinstance(test, ast.Attribute) else ''
      if name == 'TYPE_CHECKING':
        rows.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
  return rows

def check_names(src, path):
  if is_skipped(path, NAMING_SKIP):
    return []
  tree = parse(src)
  ignored = {n for n, line in enumerate(src.split('\n'), 1) if NAMING_IGNORE in line} | type_checking_rows(tree)
  found = []
  aliases = set()  # ids of the Name nodes that hold a 'type X = ...' name
  members = set()  # ids of the Name nodes that are enum members, their names are the point of an enum
  for node in ast.walk(tree):
    if type(node) not in NAMED_NODES:
      continue
    if isinstance(node, ast.TypeAlias):
      # a type alias is a type, so it is checked like a class instead of like a variable
      # (ast.walk reaches the alias before its name node, so the name is skipped below)
      aliases.add(id(node.name))
      first = node.name.id.lstrip('_')[:1]
      if first and not first.isupper():
        found.append((node.lineno, f'type {node.name.id}: must start with an uppercase letter'))
      continue
    if isinstance(node, ast.Name) and (id(node) in aliases or id(node) in members):
      continue
    if isinstance(node, ast.ClassDef):
      if is_enum(node):  # ast.walk reaches the class before its body, so its members are known in time
        members.update(id(name) for name in enum_members(node))
      first = node.name.lstrip('_')[:1]
      if first and not first.isupper():
        found.append((node.lineno, f'class {node.name}: must start with an uppercase letter'))
      continue
    name = None
    row = 0
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
      name, row = node.name, node.lineno
    elif isinstance(node, ast.arg):
      name, row = node.arg, node.lineno
    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
      name, row = node.id, node.lineno
    elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
      if isinstance(node.value, ast.Name) and node.value.id in ('self', 'cls'):
        name, row = node.attr, node.lineno
    elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
      name, row = node.name, node.lineno
    if name and not ok_name(name):
      found.append((row, f'{name}: not snake_case (each _ part must be all upper or all lower)'))
  return [f'{path}:{row}: {msg}' for row, msg in sorted(found) if row not in ignored]

# --- self test ---

CASES = [
  ('quotes', 'x = "a"\ny = "it\'s"\nz = f"{a}"\nw = "say \\"hi\\""\n', "x = 'a'\ny = \"it's\"\nz = f'{a}'\nw = 'say \"hi\"'\n"),
  ('quotes keep triple', 'def f():\n  """Doc."""\n', 'def f():\n  """Doc."""\n'),
  ('operators', 'x=1+2*3\ny=a**-b\n', 'x = 1 + 2 * 3\ny = a ** -b\n'),
  ('unary and star', 'f(*args,**kw)\nz=[-1,+2,~3]\n', 'f(*args, **kw)\nz = [-1, +2, ~3]\n'),
  ('kwargs and defaults', 'def f(a: int=1, *, b=2)->int:\n  return f(a=1,b=-2)\n', 'def f(a: int = 1, *, b = 2) -> int:\n  return f(a = 1, b = -2)\n'),
  ('comma removed', 'x = (1 ,2,)\n', 'x = (1, 2)\n'),
  ('comma single tuple kept', 'y = (1, )\nv = (1,)\n', 'y = (1, )\nv = (1,)\n'),
  ('comma call always removed', 'z = f(1,2,)\n', 'z = f(1, 2)\n'),
  ('comma list always removed', 'w = [1,]\n', 'w = [1]\n'),
  ('comma dict always removed', 'd = {1: 2,}\n', 'd = {1: 2}\n'),
  ('comma subscript tuple kept', 'a[1,]\n', 'a[1,]\n'),
  ('comma unpacking tuple kept', "x = a\n(v,) = f()\ny = [b]\n(w,) = f()\nz = 'c'\n(u,) = f()\n", "x = a\n(v,) = f()\ny = [b]\n(w,) = f()\nz = 'c'\n(u,) = f()\n"),
  ('comma multiline kept across lines', 'x = (\n  1,\n  2,\n)\n', 'x = (\n  1,\n  2\n)\n'),
  ('comma fstring element not eaten', "x = ['a', FENCE, f'{ROOT.name}/']\n", "x = ['a', FENCE, f'{ROOT.name}/']\n"),
  ('fstring untouched', "x = f'{a=}{b+1}'\n", "x = f'{a=}{b+1}'\n"),
  ('except star', 'try:\n  pass\nexcept* E:\n  pass\n', 'try:\n  pass\nexcept* E:\n  pass\n'),
  ('indent', 'if a:\n    b = (1,\n        2)\n    # note\n    c = 1\n', 'if a:\n  b = (1,\n      2)\n  # note\n  c = 1\n'),
  ('hanging layout kept', "if a:\n  await send({'t': 1, 's': 2,\n      'h': [3]})\n", "if a:\n  await send({'t': 1, 's': 2,\n      'h': [3]})\n"),
  ('hanging brackets', 'def f(\n      a,\n      b\n):\n  return g(\n    h(\n        1\n    ),\n    2\n  )\n', 'def f(\n  a,\n  b\n):\n  return g(\n    h(\n      1\n    ),\n    2\n  )\n'),
  ('blank lines', 'a = 1   \n\n\n\nb = 2\n\n\n', 'a = 1\n\nb = 2\n'),
  ('crlf to lf', 'a = 1\r\nb = 2\r\n', 'a = 1\nb = 2\n'),
  ('strings untouched', 's = """\n\n\n  x   \n"""\n', 's = """\n\n\n  x   \n"""\n'),
  ('imports by length', 'import sys\nimport asyncio\nfrom enum import IntEnum\nimport os\n', 'import os\nimport sys\nimport asyncio\nfrom enum import IntEnum\n'),
  ('imports same length alphabetical', 'import re\nimport os\n', 'import os\nimport re\n'),
  ('imports in groups', 'from .x import y\nimport orjson\nimport sys\nimport os\nz = 1\n', 'import os\nimport sys\nimport orjson\nfrom .x import y\n\nz = 1\n'),
  ('imports future stays first', 'from __future__ import annotations\nimport os\n', 'from __future__ import annotations\nimport os\n'),
  ('imports blank lines', 'import sys\n\nimport os\n\n\n\nz = 1\n', 'import os\nimport sys\n\nz = 1\n'),
  ('imports names sorted', 'from enum import IntEnum, auto, Flag as F\n', 'from enum import Flag as F, IntEnum, auto\n'),
  ('imports comment left alone', 'import sys\n# note\nimport os\n', 'import sys\n# note\nimport os\n'),
  ('imports multiline kept', 'import sys\nfrom enum import (\n  IntEnum,\n  auto,\n)\nimport os\n', 'import os\nimport sys\nfrom enum import (\n  IntEnum,\n  auto\n)\n'),
  ('imports not at top', 'def f():\n  import sys\n  import os\n', 'def f():\n  import sys\n  import os\n'),
  ('imports import before from', 'from a import b\nimport numpy_extra\n', 'import numpy_extra\nfrom a import b\n'),
  ('imports lazy', 'lazy import sys\nimport os\nlazy from enum import IntEnum, auto, Flag as F\n\ndef f():\n  return sys, IntEnum, auto, F\n', 'import os\n\nlazy import sys\nlazy from enum import Flag as F, IntEnum, auto\n\ndef f():\n  return sys, IntEnum, auto, F\n'),
  ('imports grouped by module', 'from .ui import Button\nfrom .core import Choice\nfrom .ui import File\n', 'from .ui import File\nfrom .ui import Button\nfrom .core import Choice\n'),
  ('imports furthest first', 'from .http import H\nfrom ..models import M\nfrom ..abc import P\nfrom .. import R\nfrom ...x import Z\n', 'from ...x import Z\nfrom .. import R\nfrom ..abc import P\nfrom ..models import M\nfrom .http import H\n'),
  ('imports grouped by module stdlib', 'from typing import Any\nfrom enum import IntEnum\nfrom typing import Concatenate\nfrom enum import Enum\n', 'from enum import Enum\nfrom enum import IntEnum\nfrom typing import Any\nfrom typing import Concatenate\n'),
  ('comments around statements', '# head\nif a:\n    b = 1\n      # between\n    c = 2\n# tail\n', '# head\nif a:\n  b = 1\n    # between\n  c = 2\n# tail\n'),
  ('comments between blocks', 'class A:\n    def f(self):\n        return 1\n        # end of f\n    # between\n\n# top\n', 'class A:\n  def f(self):\n    return 1\n    # end of f\n# between\n\n# top\n'),
  ('comment above a dedent', 'if a:\n    if b:\n        c = 1\n  # odd\n    d = 2\n', 'if a:\n  if b:\n    c = 1\n# odd\n  d = 2\n'),
  ('methods ordered', 'class A:\n  def b(self):\n    return 1\n\n  def __len__(self):\n    return 2\n\n  def __init__(self):\n    pass\n\n  def a(self):\n    return 3\n', 'class A:\n  def __init__(self):\n    pass\n\n  def b(self):\n    return 1\n\n  def a(self):\n    return 3\n\n  def __len__(self):\n    return 2\n'),
  ('methods keep decorators and comments', 'class A:\n  # about len\n  def __len__(self):\n    return 0\n  @property\n  def x(self):\n    return 1\n', 'class A:\n  @property\n  def x(self):\n    return 1\n  # about len\n  def __len__(self):\n    return 0\n'),
  ('methods skipped when attributes between', 'class A:\n  def __len__(self):\n    return 0\n  y = 1\n  def a(self):\n    return 1\n', 'class A:\n  def __len__(self):\n    return 0\n  y = 1\n  def a(self):\n    return 1\n'),
  ('lazy added', 'import uuid\n\ndef f():\n  return uuid.uuid4()\n', 'lazy import uuid\n\ndef f():\n  return uuid.uuid4()\n'),
  ('lazy skips import time use', 'from enum import IntEnum\n\nclass A(IntEnum):\n  B = 1\n', 'from enum import IntEnum\n\nclass A(IntEnum):\n  B = 1\n'),
  ('lazy block with multiline', 'lazy from enum import (\n  auto\n)\nimport os\n\ndef f():\n  return auto\n', 'import os\n\nlazy from enum import (\n  auto\n)\n\ndef f():\n  return auto\n'),
  ('bad lazy removed', 'lazy from enum import IntEnum\n\nclass A(IntEnum):\n  B = 1\n', 'from enum import IntEnum\n\nclass A(IntEnum):\n  B = 1\n'),
  ('lazy re-export', 'from .web import App\nfrom .core import Choice\n', 'from .core import Choice\n\nlazy from .web import App\n'),
  ('stub file shape', 'from typing import Any\n\nclass A:\n  x: Any # TODO\n\n  def f(self, a = ..., *, b: int = ...) -> None: ...\n', 'lazy from typing import Any\n\nclass A:\n  x: Any # TODO\n\n  def f(self, a = ..., *, b: int = ...) -> None: ...\n')
]
NAME_CASES = [
  ('thing = 1\npoint_RTS = 2\nRTS_point = 3\nRTS = 4\nclass ABC: pass\nclass CoolCar: pass\n', 0),
  ('blueThing = 1\n', 1),
  ('class aBC: pass\nclass cOOlCAr: pass\n', 2),
  ('def doThing(selfThing): pass\n', 2),
  ('blueThing = 1  # naming: ignore\n', 0),
  ('type Method[**P, R] = Callable[Concatenate[Any, P], R]\ntype Alias = int\ntype _Private = int\n', 0),
  ('type method = int\n', 1),
  ('from enum import IntEnum\nclass A(IntEnum):\n  Primary = 1\n  Blurple = 1\n', 0),
  ('import enum\nclass A(enum.StrEnum):\n  Small = "a"\n  Large: str = "b"\n', 0),
  ('from enum import IntFlag\nclass A(IntFlag):\n  Read = 1\n', 0),
  ('class A:\n  Primary = 1\n', 1),
  ('from enum import Enum\nclass A(Enum):\n  Primary = 1\n  def doThing(self): pass\n', 1),
  ('from enum import Enum\nclass A(Enum):\n  Primary = 1\n  def f(self):\n    badName = 1\n', 1),
  ('from enum import Enum\nclass a(Enum):\n  Primary = 1\n', 1),
  ('from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n  from .x import BaseBucket\nelse:\n  BaseBucket = object\n', 0),
  ('import typing\nif typing.TYPE_CHECKING:\n  pass\nelse:\n  BaseBucket = object\nBaseOther = 1\n', 1)
]
TEXT_CASES = [
  ('no trailing newline', 'readme body', 'readme body\n'),
  ('crlf', 'a = 1\r\nb = 2', 'a = 1\nb = 2\n'),
  ('many trailing blanks collapse to one newline', 'a\n\n\n\n', 'a\n'),
  ('mid-file blanks kept', 'a\n\nb\n', 'a\n\nb\n'),
  ('empty file stays empty', '', ''),
  ('trailing spaces', '- run: uv build \nname: x\t\n', '- run: uv build\nname: x\n')
]
TOML_CASES = [
  ('toml indent', "a = [\n'x',\n    'y'\n]\n", "a = [\n  'x',\n  'y'\n]\n"),
  ('toml comma multiline', "a = [\n  'x',\n  'y',\n]\n", "a = [\n  'x',\n  'y'\n]\n"),
  ('toml comma one line', "a = ['x', 'y', ]\nb = ['x', 'y',]\n", "a = ['x', 'y']\nb = ['x', 'y']\n"),
  ('toml comment after comma', "a = [\n  'x', # one\n  'y', # two\n]\n", "a = [\n  'x', # one\n  'y' # two\n]\n"),
  ('toml headers and keys', '[tool.x]\n  a = 1\n  [tool.y]\nb = 2\n', '[tool.x]\na = 1\n[tool.y]\nb = 2\n'),
  ('toml strings untouched', "a = '''\n  x,\n   ]\n'''\nb = ['#', 'a,]']\n", "a = '''\n  x,\n   ]\n'''\nb = ['#', 'a,]']\n"),
  ('toml inline table', 'a = {x = [1, 2,], y = 3,}\n', 'a = {x = [1, 2], y = 3}\n'),
  ('toml quotes', '[project]\nname = "x"\nlist = ["a", "b"]\n"a.b" = "c"\n', "[project]\nname = 'x'\nlist = ['a', 'b']\n'a.b' = 'c'\n"),
  ('toml quotes left alone', 'a = "it\'s"\nb = "tab\\t"\nc = """\nx\n"""\nd = "#"  # "e"\n', 'a = "it\'s"\nb = "tab\\t"\nc = """\nx\n"""\nd = \'#\'  # "e"\n'),
  ('toml quotes with comma removal', 'a = [\n  "x",\n  "y",\n]\n', "a = [\n  'x',\n  'y'\n]\n")
]

def selftest():
  failures = 0
  for label, before, want in CASES:
    got, error = format_source(before)
    again, _ = format_source(got)
    if error or got != want or again != got:
      failures += 1
      print(f'FAIL {label}: error = {error}\n  want {want!r}\n  got  {got!r}\n  again {again!r}')
  for src, count in NAME_CASES:
    got = check_names(src, 'test')
    if len(got) != count:
      failures += 1
      print(f'FAIL names {src!r}: wanted {count}, got {got}')
  skipped = check_names('Default = 1\n', 'examples/deploy/cloudflare/cloudflare.py')
  if skipped:
    failures += 1
    print(f'FAIL names skip: wanted none for a file in NAMING_SKIP, got {skipped}')
  if not (
    is_skipped('a/b/c.py', {'c.py'}) and is_skipped('a/b/c.py', {'a/b/'}) and is_skipped('a/b/c.py', {'b'})
    and is_skipped('a/b/c.py', {'a/b/c.py'}) and not is_skipped('a/bb/c.py', {'a/b/'})
    and not is_skipped('x/a/b/c.py', {'a/b/'}) and not is_skipped('a/b/c.py', {'d.py'})
  ):
    failures += 1
    print('FAIL is_skipped')
  got, error = format_source('lazy import os\n', [fix_eager_imports])
  if error or got != 'import os\n':
    failures += 1
    print(f'FAIL eager imports: got {got!r}, error = {error}')
  for label, before, want in TEXT_CASES:
    got = normalize_text(before)
    if got != want:
      failures += 1
      print(f'FAIL text {label}: want {want!r}, got {got!r}')
  for label, before, want in TOML_CASES:
    got = format_text(Path('x.toml'), before)
    if got != want or format_text(Path('x.toml'), got) != got:
      failures += 1
      print(f'FAIL {label}: want {want!r}, got {got!r}')
  stub_src = 'from typing import Any\nimport asyncio\nx = "a"\n\n\ny=1\n'
  stub_want = 'import asyncio\nfrom typing import Any\n\nx = "a"\n\n\ny=1\n'
  got, error = format_source(stub_src, STUB_PASSES)
  if error or got != stub_want:
    failures += 1
    print(f'FAIL stub passes: want {stub_want!r}, got {got!r}')
  if 'No newline' not in diff('x', 'a', 'a\n') or '\\r' not in diff('x', 'a\r\n', 'a\n'):
    failures += 1
    print('FAIL diff output')

  def breaks_tree(src):
    return src.replace('1', '2')

  saved = PASSES[:]
  PASSES[:] = [fix_quotes, breaks_tree]
  try:
    got = format_source('x = "a" + 1\n')
  finally:
    PASSES[:] = saved
  want = ('x = "a" + 1\n', 'breaks_tree changed the AST')
  if got != want:
    failures += 1
    print(f'FAIL error names the pass: want {want!r}, got {got!r}')
  total = len(CASES) + len(NAME_CASES) + len(TEXT_CASES) + len(TOML_CASES) + 6  # + the naming skip, skip list, eager, stub, diff and AST checks
  print(f'{total - failures} passed, {failures} failed')
  return 1 if failures else 0

# --- file discovery ---

def find_files():
  """Every *.py and *.pyi file in the repo, and the other text files that should still end with
  exactly one LF. One walk that never goes into EXCLUDE_DIRS, instead of one full walk per pattern."""
  python = []
  text = []
  for folder, dirs, names in os.walk('.'):
    dirs[:] = [name for name in dirs if name not in EXCLUDE_DIRS]
    for name in names:
      lowered = os.path.normcase(name)
      if lowered.endswith(PYTHON_SUFFIXES):
        python.append(Path(folder, name))
      elif TEXT_NAME.match(lowered):
        text.append(Path(folder, name))
  return sorted(python), sorted(text)

# --- command line ---

def ruff(*args):
  # the Ruff next to this Python (the project's version) first, then PATH, then the `uv tool` folder
  name = 'ruff.exe' if os.name == 'nt' else 'ruff'
  local = Path(sysconfig.get_path('scripts'), name)
  tool = Path.home() / '.local' / 'bin' / name
  found = str(local) if local.is_file() else shutil.which('ruff')
  if not found and tool.is_file():
    found = str(tool)
  command = [found] if found else [sys.executable, '-m', 'ruff']
  return subprocess.run([*command, *args], check = False).returncode

def read(path):
  with path.open(encoding = 'utf-8', newline = '') as file:
    return file.read()

def write(path, text):
  with path.open('w', encoding = 'utf-8', newline = '') as file:
    file.write(text)

@cache
def use_color():
  if not sys.stdout.isatty() or 'NO_COLOR' in os.environ:
    return False
  if os.name == 'nt':
    os.system('')  # enables ANSI colors in the Windows console
  return True

def diff(path, old, new):
  """Unified diff, colored like git when printing to a terminal."""
  import difflib  # only --diff needs it, and on 3.15 importing it costs ~20 ms (it pulls in dataclasses)
  color = use_color()
  before = io.StringIO(old).readlines()
  after = io.StringIO(new).readlines()
  out = []
  for i, line in enumerate(difflib.unified_diff(before, after, str(path), str(path))):
    text = line.rstrip('\n')
    if text.endswith('\r'):
      text = text[:-1] + '\\r'
    code = None
    if i < 2:
      code = '1'
    elif text.startswith('@@'):
      code = '36'
    elif text.startswith('-'):
      code = '31'
    elif text.startswith('+'):
      code = '32'
    out.append(f'\033[{code}m{text}\033[0m' if color and code else text)
    if not line.endswith('\n'):
      out.append('\\ No newline at end of file')
  return '\n'.join(out)

def main(argv):
  mode = argv[0] if argv else ''
  if len(argv) > 1 or mode not in MODES:
    print(__doc__)
    return 2
  if mode == '--selftest':
    return selftest()

  py_files, txt_files = find_files()
  before_py = {p: read(p) for p in py_files}

  if mode == '--check':
    failed = ruff('check', '.') != 0
  elif mode == '--diff':
    failed = ruff('check', '--diff', '.') != 0
  else:
    failed = ruff('check', '--fix', '--show-fixes', '.') != 0

  for path in py_files:
    current = before_py[path] if mode else read(path)
    new, error = format_source(current, passes_for(path))
    if error:
      print(f'Skipped {path}: {error}')
      failed = True
      continue
    if mode == '--check' and new != current:
      print(f'Would reformat {path}')
      failed = True
    elif mode == '--diff' and new != current:
      print(diff(path, current, new))
    elif not mode:
      if new != current:
        write(path, new)
      if new != before_py[path]:
        print(f'Reformatted {path}')
    if path.suffix == '.pyi':
      continue  # stubs mirror the source, which is already name-checked
    for message in check_names(new if not mode else current, path):  # files in NAMING_SKIP return nothing
      print(message)
      failed = True

  for path in txt_files:
    try:
      current = read(path)
    except UnicodeDecodeError:
      continue
    new = format_text(path, current)
    if new == current:
      continue
    if mode == '--check':
      print(f'Would fix formatting in {path}')
      failed = True
    elif mode == '--diff':
      print(diff(path, current, new))
    else:
      write(path, new)
      print(f'Fixed formatting in {path}')

  return 1 if failed else 0

if __name__ == '__main__':
  sys.exit(main(sys.argv[1:]))
