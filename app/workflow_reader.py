"""Reads what the server has to know about an activity from its file, without running the file.

The activities run on another machine. What they import may be missing here, or may not work here.
"""
import ast
import sys
from pathlib import Path


def read_texts(file: Path, *names: str) -> list:
    """The texts that a file gives to these names at its top level. An error says which of them is not a plain text."""
    found = {}
    for node in _parse(file).body:
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for target in getattr(node, 'targets', None) or [node.target]:
                if isinstance(target, ast.Name):
                    found[target.id] = None if isinstance(node, ast.AugAssign) else getattr(node.value, 'value', None)
    for name in names:
        if not isinstance(found.get(name), str):
            raise ValueError('%s must be a plain text at the top level of the file' % name)
    return [found[name] for name in names]


def find_packages(file: Path, program: Path, seen: set = None) -> set:
    """What a file imports, also through other files of the program, and Python does not bring along."""
    seen = seen or set()
    seen.add(file)
    found = set()
    for node in ast.walk(_parse(file)):
        folder, names = program, []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            folder = file.parents[node.level - 1] if node.level else program
            names = ['.'.join(filter(None, (node.module, alias.name))) for alias in node.names]
        elif isinstance(node, ast.Call) and node.args and getattr(node.func, 'attr', getattr(node.func, 'id', None)) == 'import_module':
            names = [node.args[0].value] if isinstance(getattr(node.args[0], 'value', None), str) else []
        for name in names:
            parts = name.split('.')
            if folder != program or folder.joinpath(parts[0]).is_dir() or folder.joinpath(parts[0] + '.py').is_file():
                own = [folder.joinpath(*parts[:n]).with_suffix('.py') for n in range(1, len(parts) + 1)]
                for other in [path for path in own if path.is_file() and path not in seen]:
                    found |= find_packages(other, program, seen)
            elif parts[0] not in sys.stdlib_module_names:
                found.add(parts[0])
    return found


def _parse(file):
    """Return the syntax tree of a Python file without running it. file is its Path."""
    return ast.parse(file.read_bytes(), str(file))
