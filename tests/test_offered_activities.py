"""The server offers every activity that the plugin ships, whatever is installed on the server.

The activities run on another machine. The server lists them and packs their files, so it needs none of their packages.
These tests need Caldera: run them from its folder, with the plugin in plugins/human.
"""
import ast
import importlib
import inspect
import io
import json
import logging
import pickle
import pkgutil
import shutil
import sys
import tarfile
import zipfile
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import aiohttp_jinja2
import jinja2
import pytest
from aiohttp import web

from app.service.data_svc import DataService
from app.utility.base_object import BaseObject
from app.utility.base_service import BaseService
from stop_at_every_line import stand_ins

PLUGIN = Path(__file__).resolve().parents[1]
FOLDER = Path('pyhuman', 'app', 'workflows')
FILES = sorted(file for file in (PLUGIN / FOLDER).glob('*.py') if not file.name.startswith('_'))
PROGRAM = {file.relative_to(PLUGIN / 'pyhuman') for file in (PLUGIN / 'pyhuman').rglob('*')
           if file.is_file() and not file.name.startswith(('_', '.')) and file.parent.name != '__pycache__'}
PROJECTS = {'bs4': 'beautifulsoup4'}  # packages that pip knows by another name

OWN_ACTIVITY = '''
%s
WORKFLOW_NAME = 'OwnActivity'
WORKFLOW_DESCRIPTION = 'An activity that somebody added'
'''


def packages(file):
    """What a file of the program imports, also through the program's other files, and Python does not bring along."""
    found = set()
    for node in ast.walk(ast.parse(file.read_text(encoding='utf-8'))):
        if isinstance(node, ast.ImportFrom) and node.level:
            found |= packages(file.parents[node.level - 1].joinpath(*node.module.split('.')).with_suffix('.py'))
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module.split('.')[0])
        elif isinstance(node, ast.Import):
            found |= {alias.name.split('.')[0] for alias in node.names}
        elif isinstance(node, ast.Call) and ast.unparse(node.func).endswith('import_module') and isinstance(node.args[0], ast.Constant):
            found.add(node.args[0].value.split('.')[0])
    return found - sys.stdlib_module_names


NEEDS = {file.name: packages(file) for file in FILES}
KNOWN = set().union(*NEEDS.values())


def forget(package):
    for name in [name for name in sys.modules if name.split('.')[0] == package]:
        del sys.modules[name]


@pytest.fixture(scope='module')
def activities():
    """File -> name and description, as the program itself has them on the machine where it runs."""
    with pytest.MonkeyPatch.context() as patch:
        for name, module in {**{name: MagicMock() for name in KNOWN}, **stand_ins()}.items():
            patch.setitem(sys.modules, name, module)
        patch.syspath_prepend(str(PLUGIN))
        forget('pyhuman')
        loaded = {file.name: importlib.import_module('pyhuman.app.workflows.' + file.stem) for file in FILES}
        forget('pyhuman')
    return {file: (module.WORKFLOW_NAME, module.WORKFLOW_DESCRIPTION) for file, module in loaded.items()}


@pytest.fixture
def plugin(monkeypatch, tmp_path):
    """A copy of the plugin in the working folder of a server that has none of the packages of the activities."""
    folder = tmp_path / 'plugins' / 'human'
    shutil.copytree(str(PLUGIN), str(folder), ignore=shutil.ignore_patterns('.git', '__pycache__', '*.tar.gz', '*.zip'))
    for name in [name for name in sys.modules if name.split('.')[0] == 'plugins']:
        monkeypatch.delitem(sys.modules, name)
    for name in KNOWN:
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(BaseService, '_services', {})
    yield folder
    forget('plugins')


@pytest.fixture
def start(plugin, aiohttp_client, caplog):
    """Starts the plugin as the server does, with the objects of an earlier start if there are any; gives a client for its routes."""
    async def _start(saved=None):
        caplog.set_level(logging.INFO)
        app, data_svc = web.Application(), DataService()
        data_svc.ram.update(saved or {})
        aiohttp_jinja2.setup(app, loader=jinja2.FileSystemLoader(str(plugin / 'templates')))
        await importlib.import_module('plugins.human.hook').enable(dict(
            app_svc=SimpleNamespace(application=app), data_svc=data_svc, auth_svc=SimpleNamespace(check_permissions=AsyncMock())))
        return await aiohttp_client(app)
    return _start


async def build(client, tasks, name='person', platform='linux', task_interval=1, task_cluster_interval=1, task_count=1, extra=()):
    """Builds a human as the page does; gives what the server answers."""
    return await client.post('/plugin/human/api', json=dict(
        index='build_human', name=name, platform=platform, task_interval=task_interval, task_cluster_interval=task_cluster_interval,
        task_count=task_count, extra=list(extra), tasks=tasks))


async def offered(client):
    return {entry['file']: (entry['name'], entry['description']) for entry in await (await client.get('/plugin/human/workflows')).json()}


class TestOfferedActivities:

    def test_subjects_are_found(self):
        assert len(FILES) >= 9
        assert len(KNOWN) >= 6
        assert len([file for file, needs in NEEDS.items() if needs]) >= 7
        assert len(PROGRAM) >= 17
        assert Path('app', 'utility', 'base_workflow.py') in PROGRAM  # every activity begins with it

    async def test_all_are_offered(self, start, activities, caplog, recwarn):
        assert await offered(await start()) == activities
        assert [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR] == []
        assert [str(entry.message) for entry in recwarn if issubclass(entry.category, SyntaxWarning)] == []

    @pytest.mark.parametrize('text', [
        OWN_ACTIVITY % 'import a_package_that_only_the_target_has',
        OWN_ACTIVITY % 'from ctypes import windll_of_the_target',
        OWN_ACTIVITY % 'raise SystemExit("this machine has no screen")',
        OWN_ACTIVITY.replace(' =', ': str =') % '',
    ], ids=['a package', 'a part of the system', 'a check that ends the program', 'names with a type'])
    async def test_an_added_one_is_offered(self, plugin, start, activities, text):
        """What the first lines of an activity need or do is a matter of the machine where it runs. Its names may have a type."""
        (plugin / FOLDER / 'own_activity.py').write_text(text, encoding='utf-8')
        try:
            client = await start()
        except SystemExit as e:
            pytest.fail('the activity ended the server: %s' % e)
        assert await offered(client) == dict(activities, **{'own_activity.py': ('OwnActivity', 'An activity that somebody added')})

    @pytest.mark.parametrize('text', [
        'def load(:', 'WORKFLOW_NAME = "OwnActivity"', OWN_ACTIVITY % 'PLACE = "caf\xe9"', 'WORKFLOW_NAME = "Own" + str(1)\nWORKFLOW_DESCRIPTION = "Added"',
        OWN_ACTIVITY % '' + 'WORKFLOW_NAME += "Two"', 'WORKFLOW_NAME = 1\nWORKFLOW_DESCRIPTION = "Added"',
        'WORKFLOW_NAME: str\nWORKFLOW_DESCRIPTION: str = "Added"',
    ], ids=['not Python', 'no description', 'another encoding', 'a name that is worked out', 'a name with an addition', 'a number', 'a type only'])
    async def test_one_that_cannot_be_read_is_named(self, plugin, start, activities, caplog, text):
        """The log names it, no wrong name is offered, and the others are offered in any case."""
        (plugin / FOLDER / 'own_activity.py').write_bytes(text.encode('latin-1'))
        assert await offered(await start()) == activities
        assert 'own_activity' in caplog.text

    async def test_what_each_one_needs_is_said(self, start, activities, caplog):
        """On the page or in the log, each time in an entry or a line that is about this activity only."""
        client = await start()
        lines = [json.dumps(entry) for entry in await (await client.get('/plugin/human/workflows')).json()]
        lines += [record.getMessage() for record in caplog.records]
        said = {}
        for file in NEEDS:
            text = ' '.join(line for line in lines if activities[file][0] in line or Path(file).stem in line).replace('-', '_')
            said[file] = {name for name in KNOWN if name in text or PROJECTS.get(name, name) in text}
        assert said == NEEDS

    @pytest.mark.parametrize('line, needs', [
        ('import os, xml.dom', set()),
        ('import far.away as near, other', {'far', 'other'}),
        ('def action():\n    from far.away import thing', {'far'}),
        ('import importlib\nimportlib.import_module("far.away")', {'far'}),
        ('from ..utility import own_helper', {'helped'}),
        ('from ..utility.own_helper import thing', {'helped'}),
        ('from app.utility.own_helper import thing', {'helped'}),
        ('import app.utility.own_helper', {'helped'}),
    ])
    def test_every_way_to_import_counts(self, plugin, line, needs):
        """The files of the program are followed, also when two of them import each other."""
        (plugin / FOLDER.parent / 'utility' / 'own_helper.py').write_text('import helped\nfrom ..workflows import own_activity', encoding='utf-8')
        file = plugin / FOLDER / 'own_activity.py'
        file.write_text(line, encoding='utf-8')
        reader = importlib.import_module('plugins.human.app.workflow_reader')
        assert reader.find_packages(file, plugin / 'pyhuman') == needs

    @pytest.mark.parametrize('chosen', [FILES[:1], FILES], ids=['one', 'all'])
    @pytest.mark.parametrize('platform', ['linux', 'darwin', 'windows-psh'])
    async def test_they_can_be_packed(self, plugin, start, activities, platform, chosen):
        """The package holds the chosen activities and the rest of the program, and its list of requirements names what they import."""
        client = await start()
        chosen = {file.name for file in chosen}
        answer = await build(client, [activities[file][0] for file in chosen], platform=platform)
        assert {entry['file'] for entry in (await answer.json() or {}).get('workflows', [])} == chosen
        if platform == 'windows-psh':
            with zipfile.ZipFile(str(plugin / 'payloads' / 'person.zip')) as package:
                files = {Path(name): package.read(name) for name in package.namelist()}
        else:
            with tarfile.open(str(plugin / 'payloads' / 'person.tar.gz')) as package:
                files = {Path(member.name): package.extractfile(member).read() for member in package if member.isfile()}
        assert {name.name for name in files if name.parent == Path('app', 'workflows')} == chosen
        others = {Path('app', 'workflows', file) for file in set(activities) - chosen}
        assert {name for name in PROGRAM - others if files.get(name) != (plugin / 'pyhuman' / name).read_bytes()} == set()
        listed = {line.split('=')[0].rstrip('<>~! \n').replace('-', '_').lower() for line in io.StringIO(files[Path('requirements.txt')].decode())}
        assert {file: NEEDS[file] for file in chosen if not {PROJECTS.get(name, name).lower() for name in NEEDS[file]} <= listed} == {}


class TestAnswers:

    async def test_a_wrong_request_gets_a_reason(self, start):
        """Every route of the plugin answers with what was asked for, or with an error that says why not."""
        client = await start()
        routes = {route.resource.canonical for route in client.app.router.routes()}
        bodies = ['', 'text', '1', '[]', '["index"]', '{}', *(json.dumps({'index': index}) for index in ('unknown', ['build_human'], None))]
        bodies += [json.dumps({'index': name, 'tasks': ['unknown']}) for name in ('build_human', 'load_human')]
        wrong = []
        for request in [(method, route, body) for route in routes for method in ('GET', 'POST', 'PUT') for body in bodies]:
            answer = await client.request(request[0], request[1], data=request[2])
            text = await answer.text()
            if text in ('', 'null') or answer.status == 500 and '"error"' not in text:
                wrong.append((*request, answer.status, text))
        assert len(routes) >= 5
        assert wrong == []


class TestStoredAgain:
    """What is stored under a name that is taken replaces what was stored there before."""

    async def test_a_second_human_of_a_name(self, start, activities):
        """The page makes the command that starts a human from this answer."""
        client = await start()
        first, second = [name for name, _ in activities.values()][:2]
        assert (await build(client, [first], extra=['echo first'])).status == 200
        human = await (await build(client, [second], platform='windows-psh', task_interval=99, task_cluster_interval=98, task_count=97)).json()
        assert [workflow['name'] for workflow in human.pop('workflows')] == [second]
        assert human == dict(name='person', platform='windows-psh', task_interval=99, task_cluster_interval=98, tasks_per_cluster=97, extra=[])
        assert [entry['platform'] for entry in await (await client.get('/plugin/human/humans')).json()] == ['windows-psh']

    async def test_a_changed_activity_after_a_restart(self, plugin, start, activities):
        """The new text and file count, also for a human that was built before."""
        own = plugin / FOLDER / 'own_activity.py'
        own.write_text(OWN_ACTIVITY % '', encoding='utf-8')
        assert (await build(await start(), ['OwnActivity'])).status == 200
        saved = pickle.dumps(BaseService.get_service('data_svc').ram)
        own.rename(own.with_name('moved_activity.py')).write_text(OWN_ACTIVITY.replace('somebody added', 'somebody changed') % '', encoding='utf-8')

        client = await start(pickle.loads(saved))
        changed = ('OwnActivity', 'An activity that somebody changed')
        assert await offered(client) == dict(activities, **{'moved_activity.py': changed})
        human, = await (await client.get('/plugin/human/humans')).json()
        assert human['workflows'] == [dict(name=changed[0], description=changed[1], file='moved_activity.py')]
        assert (await build(client, ['OwnActivity'])).status == 200

    def test_every_field_is_taken_over(self, plugin):
        """Finds the kinds of objects of the plugin and their fields itself. Whoever holds the first object sees the new values."""
        package = importlib.import_module('plugins.human.app')
        modules = [importlib.import_module('%s.%s' % (package.__name__, module.name)) for module in pkgutil.iter_modules(package.__path__)]
        kinds = [kind for module in modules for _, kind in inspect.getmembers(module, inspect.isclass)
                 if issubclass(kind, BaseObject) and kind.__module__ == module.__name__]
        changed = []
        for kind in kinds:
            values = dict.fromkeys(inspect.signature(kind).parameters, 'first')
            own = [field for field in values if kind(**dict(values, **{field: 'other'})).unique == kind(**values).unique]
            ram = defaultdict(list)
            stored = kind(**values).store(ram)
            for value in ('second', '', 0, ['third'], []):
                new = kind(**dict(values, **dict.fromkeys(own, value)))
                assert new.store(ram) is stored
                assert sum(ram.values(), []) == [stored]
                shown = {name: field for name, field in vars(stored).items() if not name.startswith('_')}
                assert (kind, shown) == (kind, {name: field for name, field in vars(new).items() if not name.startswith('_')})
            changed += own
        assert len(kinds) >= 2
        assert len(changed) >= 8
