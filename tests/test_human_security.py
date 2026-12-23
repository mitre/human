import ast
import importlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from stop_at_every_line import show, stand_ins

PLUGIN_DIR = os.path.join(os.path.dirname(__file__), '..')
WORKFLOWS_DIR = os.path.join(PLUGIN_DIR, 'pyhuman', 'app', 'workflows')
DOWNLOAD_FILES_PATH = os.path.join(WORKFLOWS_DIR, 'download_files.py')
EXECUTE_COMMAND_PATH = os.path.join(WORKFLOWS_DIR, 'execute_command.py')
REQUIREMENTS_PATH = os.path.join(PLUGIN_DIR, 'requirements.txt')


class TestDownloadFilesSecurity:
    """Security tests for download_files.py via AST analysis."""

    @pytest.fixture(autouse=True)
    def _load_source(self):
        with open(DOWNLOAD_FILES_PATH, 'r', encoding='utf-8') as f:
            self.source = f.read()
        self.tree = ast.parse(self.source)

    def test_no_verify_false(self):
        """Ensure requests calls use verify=True, never verify=False."""
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_requests_call = (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == 'requests'
                and func.attr in ('get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'request')
            )
            if not is_requests_call:
                continue
            for keyword in node.keywords:
                if keyword.arg == 'verify':
                    assert not (
                        isinstance(keyword.value, ast.Constant)
                        and keyword.value.value is False
                    ), (
                        f"Found verify=False at line {keyword.value.lineno} "
                        f"in download_files.py — this disables TLS certificate "
                        f"verification"
                    )

    def test_requests_calls_have_timeout(self):
        """Ensure every requests.get/post call includes a timeout parameter."""
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            # Detect requests.get(...), requests.post(...), etc.
            func = node.func
            is_requests_call = (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == 'requests'
                and func.attr in ('get', 'post', 'put', 'patch', 'delete', 'head', 'options')
            )
            if is_requests_call:
                keyword_names = [kw.arg for kw in node.keywords if kw.arg is not None]
                assert 'timeout' in keyword_names, (
                    f"requests.{func.attr}() call at line {node.lineno} "
                    f"in download_files.py is missing a timeout parameter"
                )

    def test_urllib_calls_have_timeout(self):
        """Ensure urllib.request.urlopen/urlretrieve calls include a timeout."""
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_urllib_call = (
                isinstance(func, ast.Attribute)
                and func.attr in ('urlopen', 'urlretrieve')
            )
            if is_urllib_call:
                keyword_names = [kw.arg for kw in node.keywords if kw.arg is not None]
                assert 'timeout' in keyword_names, (
                    f"urllib call {func.attr}() at line {node.lineno} "
                    f"in download_files.py is missing a timeout parameter"
                )

    def test_no_unverified_context_import(self):
        """Ensure download_files.py does not import _create_unverified_context."""
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom):
                if node.module and ('ssl' in node.module):
                    for alias in node.names:
                        assert alias.name != '_create_unverified_context', (
                            f"Found import of _create_unverified_context at "
                            f"line {node.lineno} — this disables SSL "
                            f"certificate verification"
                        )
            if isinstance(node, ast.Attribute):
                if (isinstance(node.value, ast.Name)
                        and node.value.id == 'ssl'
                        and node.attr == '_create_unverified_context'):
                    pytest.fail(
                        "Found ssl._create_unverified_context reference — "
                        "this disables SSL certificate verification"
                    )

    def test_no_unverified_context(self):
        """Ensure _create_unverified_context is not referenced anywhere."""
        assert '_create_unverified_context' not in self.source, (
            "Found '_create_unverified_context' in download_files.py — "
            "this disables SSL certificate verification"
        )


class TestExecuteCommandSecurity:
    """Security tests for execute_command.py via AST analysis."""

    @pytest.fixture(autouse=True)
    def _load_source(self):
        with open(EXECUTE_COMMAND_PATH, 'r', encoding='utf-8') as f:
            self.source = f.read()
        self.tree = ast.parse(self.source)

    def test_no_shell_true(self):
        """Ensure subprocess calls do not use shell=True."""
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_subprocess_call = (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == 'subprocess'
            ) or (
                isinstance(func, ast.Name)
                and func.id in ('Popen', 'call', 'run', 'check_call', 'check_output')
            )
            if is_subprocess_call:
                for keyword in node.keywords:
                    if keyword.arg == 'shell':
                        assert not (
                            isinstance(keyword.value, ast.Constant)
                            and keyword.value.value is True
                        ), (
                            f"Found shell=True at line {node.lineno} "
                            f"in execute_command.py — use shlex.split() with "
                            f"shell=False instead"
                        )


class TestRequirements:
    """Test that requirements.txt pins safe dependency versions."""

    def test_selenium_version_minimum(self):
        """Ensure selenium >= 4.14.0 to avoid known vulnerabilities."""
        with open(REQUIREMENTS_PATH, 'r', encoding='utf-8') as f:
            content = f.read()

        # Find selenium line
        selenium_line = None
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith('selenium'):
                selenium_line = stripped
                break

        assert selenium_line is not None, (
            "selenium not found in requirements.txt"
        )

        # Extract version
        match = re.search(r'selenium\s*[=<>!~]+\s*([0-9]+(?:\.[0-9]+)*)', selenium_line)
        assert match is not None, (
            f"Could not parse selenium version from: {selenium_line}"
        )
        version_str = match.group(1)
        version_parts = tuple(int(x) for x in version_str.split('.'))
        required_min = (4, 14, 0)
        assert version_parts >= required_min, (
            f"selenium version {version_str} is below minimum 4.14.0 — "
            f"upgrade to fix known CVEs"
        )


class TestWorkflowImports:
    """Ensure all workflow modules are valid Python via ast.parse."""

    def _get_workflow_files(self):
        workflows = []
        for fname in os.listdir(WORKFLOWS_DIR):
            if fname.endswith('.py') and not fname.startswith('_'):
                workflows.append(fname)
        return sorted(workflows)

    def test_workflow_files_exist(self):
        """At least one workflow module should exist."""
        workflows = self._get_workflow_files()
        assert len(workflows) > 0, "No workflow files found"

    def test_workflow_files_parse(self):
        """All workflow .py files should be valid Python (parseable with ast)."""
        for fname in self._get_workflow_files():
            fpath = os.path.join(WORKFLOWS_DIR, fname)
            with open(fpath, 'r', encoding='utf-8') as f:
                source = f.read()
            try:
                ast.parse(source)
            except SyntaxError as e:
                pytest.fail(
                    f"Workflow {fname} has a syntax error: {e}"
                )


class TestSlowSites:
    """A site that does not answer must not stop the simulated person for ever."""

    def test_every_call_to_the_network_has_a_timeout(self):
        calls = {}
        for file in Path(PLUGIN_DIR).rglob('*.py'):
            for node in ast.walk(ast.parse(file.read_text(encoding='utf-8'))):
                if isinstance(node, ast.Call) and re.fullmatch(
                        r'requests\.(get|post|put|patch|delete|head|options|request)|(.*\.)?(urlopen|urlretrieve|create_connection)',
                        ast.unparse(node.func)):
                    calls['%s:%d' % (file.name, node.lineno)] = any(keyword.arg == 'timeout' for keyword in node.keywords)
        assert len(calls) >= 5
        assert [call for call, has_timeout in calls.items() if not has_timeout] == []


WORKFLOWS = sorted(name[:-3] for name in os.listdir(WORKFLOWS_DIR) if name.endswith('.py') and not name.startswith('_'))
PAGES = {
    'no answer': None, 'an empty page': '', 'a page that says busy': '<html>busy</html>', 'no picture': '{}',
    'a picture at another address': '{"img": "https://example.com/a.png"}'
}


class TestPersonGoesOn:
    """Whatever goes wrong in one task, the simulated person goes on with the next one."""

    @pytest.fixture
    def program(self, monkeypatch, tmp_path):
        """The program with stand-ins for what the server does not need. No browser, program or site is opened."""
        for name, module in stand_ins().items():
            monkeypatch.setitem(sys.modules, name, module)
        for name in [name for name in sys.modules if name.split('.')[0] == 'pyhuman']:
            monkeypatch.delitem(sys.modules, name)
        monkeypatch.syspath_prepend(PLUGIN_DIR)
        monkeypatch.setattr('time.sleep', lambda seconds: None)
        monkeypatch.setattr('subprocess.Popen', MagicMock(side_effect=FileNotFoundError))
        monkeypatch.setattr('os.startfile', MagicMock(side_effect=FileNotFoundError), raising=False)
        monkeypatch.setenv('HOME', str(tmp_path))
        monkeypatch.setenv('USERPROFILE', str(tmp_path))
        (tmp_path / 'Downloads').mkdir()
        yield importlib.import_module('pyhuman.human')
        for name in [name for name in sys.modules if name.split('.')[0] == 'pyhuman']:
            del sys.modules[name]

    @staticmethod
    def show(page, monkeypatch):
        answer = show(sys.modules, page)
        monkeypatch.setattr('urllib.request.urlopen', answer)
        monkeypatch.setattr('requests.get', answer)

    def test_all_workflows_are_found(self):
        assert len(WORKFLOWS) >= 9

    @pytest.mark.parametrize('page', PAGES.values(), ids=PAGES)
    @pytest.mark.parametrize('name', WORKFLOWS)
    def test_after_a_task_that_failed(self, program, monkeypatch, capsys, name, page):
        """The program says why the task failed, and waits a little even when its intervals are the shortest."""
        self.show(page, monkeypatch)
        workflow = importlib.import_module('pyhuman.app.workflows.' + name).load()
        work, turns, reasons, waits = workflow.action, [], [], []

        def action(extra):
            if len(turns) == 40:  # enough for everything that a workflow chooses between
                raise KeyboardInterrupt
            turns.append(name)
            try:
                work(extra)
            except Exception as e:
                reasons.append('{}: {}'.format(type(e).__name__, e))
                raise

        workflow.action = action
        random.seed(1)
        monkeypatch.setattr(program, 'sleep', waits.append)
        with pytest.raises(KeyboardInterrupt):
            program.emulation_loop([workflow], 10, 1, 1, ['no-such-program'])
        said = [line for line in capsys.readouterr().out.splitlines() if line.startswith('Error in this task')]
        assert len(said) == len(reasons) == len([seconds for seconds in waits if seconds >= 1])
        assert [reason for reason, line in zip(reasons, said) if not line.endswith(reason)] == []

    @pytest.mark.parametrize('stop', [KeyboardInterrupt, SystemExit])
    def test_but_not_after_a_stop(self, program, monkeypatch, stop):
        monkeypatch.setattr(program, 'sleep', MagicMock(side_effect=[None, AssertionError('went on')]))
        workflow = MagicMock(action=MagicMock(side_effect=stop))
        with pytest.raises(stop):
            program.emulation_loop([workflow], 2, 1, 1, [])

    def test_file_is_saved(self, program, monkeypatch, tmp_path):
        self.show('{"img": "https://imgs.xkcd.com/comics/a.png"}', monkeypatch)
        importlib.import_module('pyhuman.app.workflows.download_files').load()._download_xkcd(str(tmp_path / 'Downloads'))
        assert (tmp_path / 'Downloads' / 'a.png').read_bytes().startswith(b'{"img"')


class TestStop:
    """A stop signal ends the program, whatever it is doing."""

    @pytest.mark.skipif(not hasattr(os, 'fork'), reason='needs a system that can copy a process')
    @pytest.mark.parametrize('stop, closing', [('SIGTERM', 'works'), ('SIGINT', 'fails')], ids=['SIGTERM', 'SIGINT, and closing the browser fails'])
    @pytest.mark.parametrize('task', WORKFLOWS)
    def test_a_signal_at_any_line_ends_the_program(self, tmp_path, task, stop, closing):
        program = tmp_path / 'program'
        shutil.copytree(os.path.join(PLUGIN_DIR, 'pyhuman'), str(program), ignore=lambda folder, names: [
            name for name in names if os.path.basename(folder) == 'workflows' and name != task + '.py'])
        (tmp_path / 'Downloads').mkdir()
        run = subprocess.run([sys.executable, str(Path(__file__).with_name('stop_at_every_line.py')), str(program), stop, closing],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=600, cwd=str(tmp_path),
                             env=dict(os.environ, HOME=str(tmp_path), PYTHONPATH='', PYTHONDONTWRITEBYTECODE='1'))
        assert run.returncode == 0, run.stderr
        ends = json.loads(run.stdout)
        assert {line: end for line, end in ends.items() if end != 'ended'} == {}, run.stderr[-2000:]
        lines = {int(line.split(':')[1]) for line in ends if line.startswith(task + '.py:')}
        inside = [{number for part in node.body for number in range(part.lineno, part.end_lineno + 1)}
                  for node in ast.walk(ast.parse((program / 'app' / 'workflows' / (task + '.py')).read_text(encoding='utf-8')))
                  if isinstance(node, ast.Try)]
        assert lines and all(lines & numbers for numbers in inside), 'a try block that the signal never met'

    def test_no_program_catches_a_stop(self):
        handlers = {}
        for file in Path(PLUGIN_DIR).rglob('*.py'):
            if file.parent.name != 'tests':
                for node in ast.walk(ast.parse(file.read_text(encoding='utf-8'))):
                    if isinstance(node, ast.ExceptHandler):
                        handlers['%s:%d' % (file.name, node.lineno)] = ast.unparse(node.type) if node.type else 'BaseException'
        assert len(handlers) >= 15
        assert {place: names for place, names in handlers.items() if re.search('BaseException|SystemExit', names)} == {}
