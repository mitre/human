"""The command that the page shows starts the human that was built, on each system that the page offers.

Node makes the command with the script of the page. Here it is split as the shell of the system does, but nothing in it runs.
These tests need Caldera: run them from its folder, with the plugin in plugins/human.
"""
import argparse
import ast
import importlib
import json
import re
import runpy
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from plugins.human.app.c_human import Human
from plugins.human.app.workflow_reader import read_texts
from stop_at_every_line import stand_ins

PLUGIN = Path(__file__).resolve().parents[1]
PROGRAM = PLUGIN / 'pyhuman'
PAGES = [str(file.relative_to(PLUGIN)) for file in sorted(PLUGIN.rglob('*.vue')) if 'commandBlock' in file.read_text(encoding='utf-8')]
SYSTEMS = [(page, system) for page in PAGES
           for system in re.findall(r'option\(value="([\w-]+)"', (PLUGIN / page).read_text(encoding='utf-8'))]

# The activities that do something with the commands of a human, and the name that Python has for each system
WORKERS = [file for file in sorted((PROGRAM / 'app' / 'workflows').glob('[!_]*.py'))
           if any(isinstance(node, ast.Name) and node.id == 'extra' for node in ast.walk(ast.parse(file.read_bytes())))]
PYTHON_NAMES = {'windows-psh': 'win32'}  # the others have the same name

SERVER = 'http://caldera:8888'

# Stands in for the browser: the script of the page, with the answers of the server
PAGE = r"""
const [page, serverIp, ...answers] = process.argv.slice(1).map((text, at) => (at < 2 ? text : JSON.parse(text)));
const source = require('fs').readFileSync(page, 'utf8');
const script = [...source.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1]
  .replace(/^import .*$/gm, '').replace('export default', 'return');
globalThis.window = { isSecureContext: true };
const component = new Function('toast', script)(() => {});
const shown = { ...component.methods, ...component.data(), serverIp, $api: { post: async () => ({ data: answers.shift() }) } };
// A field with a list shows nothing when an entry is chosen before it is in the list
const fields = [...source.matchAll(/model="(\w+)"(?:(?!model=)[\s\S])*?for="\(\w+, index\) in (\w+)"/g)];
if (!fields.length) console.error('no field with a list is found');
for (const [, field, list] of fields) {
  let chosen = shown[field];
  Object.defineProperty(shown, field, { enumerable: true, get: () => chosen, set: (at) => {
    if (at !== -1 && !(at in shown[list])) console.error(`${field}: ${at} is chosen before it is in ${list}`);
    chosen = at;
  } });
}
Object.preventExtensions(shown); // the page draws anew only for what is in its data from the start
"""
# There is one human, and it is chosen
CHOOSE = PAGE + r"""
Object.assign(shown, { humans: answers, selectedHuman: 0 }).renderCommandBlock();
console.log(shown.commandBlock);
"""
# Builds one human after the other. The page makes the command again only when another entry is chosen.
BUILD = PAGE + r"""
(async () => {
  while (answers.length) {
    const before = shown.selectedHuman;
    Object.assign(shown, { humanName: 'any', selectedPlatform: 'linux', selectedWorkflows: ['any'] }).generateHuman2();
    await new Promise((done) => setTimeout(done));
    if (shown.selectedHuman !== before) shown.renderCommandBlock();
  }
  console.log(JSON.stringify([shown.humans, shown.commandBlock]));
})();
"""

# The elements that use the clipboard, and whether the page shows them. A browser gives the clipboard only to a page that it calls secure.
COPY = PAGE + r"""
[window.isSecureContext] = answers;
Object.assign(shown, component.data());
const copying = Object.keys(component.methods).filter((name) => String(component.methods[name]).includes('navigator.clipboard'));
const elements = source.split('\n').filter((line) => copying.some((name) => line.includes(`="${name}(`)));
const isShown = (condition) => !condition || Boolean(new Function('page', `with (page) return ${condition[1]}`)(shown));
console.log(JSON.stringify(elements.map((element) => isShown(element.match(/v-if="([^"]+)"/)))));
"""

# Presses the button twice at once, and once more after the answer. That is a refusal when there is no human. Prints how many requests went out.
PRESS = PAGE + r"""
(async () => {
  let sent = 0;
  const [human] = answers;
  console.error = () => {};
  shown.$api.post = async () => {
    sent += 1;
    if (!human) throw new Error('refused');
    return { data: human };
  };
  for (const atOnce of [2, 1]) {
    for (let press = 0; press < atOnce; press += 1) Object.assign(shown, { humanName: 'any', selectedPlatform: 'linux', selectedWorkflows: ['any'] }).generateHuman2();
    await new Promise((done) => setTimeout(done));
  }
  console.log(sent);
})();
"""

# Prints what comes into the clipboard, first without a choice, then with one
CLIPBOARD = PAGE + r"""
(async () => {
  const copied = [];
  Object.defineProperty(globalThis, 'navigator', { value: { clipboard: { writeText: async (text) => copied.push(text) } } });
  shown.copyCommand();
  Object.assign(shown, { humans: answers, selectedHuman: 0 }).renderCommandBlock();
  shown.copyCommand();
  console.log(JSON.stringify([copied, shown.commandBlock]));
})();
"""


# Opens the page with a slow server, which has some humans. Somebody builds another one before the list of them has come, and it stays chosen. Prints the
# names in the list, the name that is chosen and the command.
SLOW = PAGE + r"""
(async () => {
  const [built, kept] = answers, waiting = [], soon = () => new Promise((done) => setTimeout(done));
  window.location = {};
  const address = shown.serverIp;
  shown.$api.get = (path) => (path.endsWith('/workflows') ? Promise.resolve({ data: [] }) : new Promise((give) => waiting.push(() => give({ data: kept }))));
  shown.$api.post = async () => ({ data: built });
  shown.initHuman();
  shown.serverIp = address;
  await soon();
  Object.assign(shown, { humanName: 'any', selectedPlatform: 'linux', selectedWorkflows: ['any'] }).generateHuman2();
  await soon();
  waiting.forEach((answer) => answer());
  await soon();
  shown.renderCommandBlock();
  console.log(JSON.stringify([shown.humans.map(({ name }) => name), shown.humans[shown.selectedHuman].name, shown.commandBlock]));
})();
"""


def run_page(code, page, *humans):
    done = subprocess.run(['node', '-e', code, str(PLUGIN / page), SERVER, *map(json.dumps, humans)], capture_output=True, text=True, timeout=60)
    assert done.stderr == ''
    return done.stdout.rstrip('\n')


def split_sh(command):
    """The words of each program that sh starts."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ''
    programs = [[]]
    for word in lexer:
        if word in ('&&', '||', ';', '|', '&'):
            programs.append([])
        else:
            programs[-1].append(word)
    return programs


def split_powershell(command):
    """The words of each program that PowerShell starts. Start-Process hands over one text, which the program splits itself.
    Not read: what PowerShell works out, such as $server + '/file'."""
    pieces = re.compile(r"""(\s+)|([;,()])|"((?:[^"\u201c-\u201e`]|`.|"")*)"|'((?:[^']|'')*)'|((?:[^\s;,()"'`]|`.)+)""", re.DOTALL)
    programs, variables, at, depth, apart = [[]], {}, 0, 0, True

    def value(text):  # only the double quote puts in the value of a variable
        return re.sub(r'`(.)|"(")|\$(\w+)', lambda found: found[1] or found[2] or variables.get(found[3], found[0]), text)

    while at < len(command):
        found = pieces.match(command, at)
        assert found, 'a quote is not closed: ' + command[at:]
        at, (space, sign, double, single, bare) = found.end(), found.groups()
        if space or sign:
            depth += {'(': 1, ')': -1}.get(sign, 0)
            assert depth >= 0 and not (sign == ';' and depth), 'the brackets do not fit before: ' + command[at:]
            if sign == ';':
                programs.append([])
        else:
            text = value(double) if double is not None else single.replace("''", "'") if single is not None else re.sub('`(.)', r'\1', bare)
            text = variables.get(text[1:], text) if apart and bare and text[0] == '$' else text
            programs[-1][len(programs[-1]) if apart else -1:] = [text if apart else programs[-1][-1] + text]
            assigned = re.fullmatch(r'\$(\w+)=(.*)', programs[-1][0], re.DOTALL)
            if assigned:
                variables[assigned[1]] = assigned[2]
        apart = bool(space or sign)
    assert not depth, 'a bracket is not closed'
    return [_started(words) if words[:1] == ['Start-Process'] else words for words in programs]


def _started(words):
    words = [word for word in words[1:] if word not in ('-Wait', '-NoNewWindow')]  # these two take no value
    given = dict(zip(words[::2], words[1::2]))
    assert len(words) == 4 and set(given) == {'-FilePath', '-ArgumentList'}, 'Start-Process cannot read this: %s' % words
    return [given['-FilePath'], *_split_windows(given['-ArgumentList'])]


def _split_windows(text):
    """As a Windows program does: only the double quote groups words. Of the backslashes before one, two stand for one, and one left over takes its
    meaning away."""
    words, is_quoted, apart = [], False, True
    for slashes, quote, space, sign in re.findall(r'(\\*)(?:(")|(\s)|([^\s"\\]|$))', text):
        if (slashes or quote or sign) and apart:
            words.append('')
            apart = False
        if quote:
            words[-1] += slashes[::2] if len(slashes) % 2 == 0 else slashes[:len(slashes) // 2] + quote
            is_quoted ^= len(slashes) % 2 == 0
            continue
        if words and not apart:
            words[-1] += slashes + (space if is_quoted else '') + sign
        apart = apart or bool(space and not is_quoted)
    return words


SHELLS = {'linux': split_sh, 'darwin': split_sh, 'windows-psh': split_powershell}
PACKED = {'windows-psh': '.zip'}  # .tar.gz for the others
MADE = ('bin/pip', 'bin/python', 'Scripts/pip.exe', 'Scripts/python.exe')  # by the command, before it uses them


def files(name, system):
    """What a command can name of a human: its archive, its folder and what is in it."""
    inside = [file.relative_to(PROGRAM).as_posix() for file in PROGRAM.rglob('*') if file.is_file()]
    return {name, name + PACKED.get(system, '.tar.gz'), *('%s/%s' % (name, file) for file in (*inside, *MADE))}


def read_options(words, monkeypatch):
    """What human.py itself makes of the words behind its name."""
    class Read(Exception):
        pass

    def stop(parser, read=argparse.ArgumentParser.parse_args):
        raise Read(vars(read(parser)))

    monkeypatch.setattr(argparse.ArgumentParser, 'parse_args', stop)
    monkeypatch.setattr('sys.argv', words)
    with pytest.raises(Read) as options:
        runpy.run_path(str(PROGRAM / 'human.py'), run_name='__main__')
    return options.value.args[0]


def check(page, system, monkeypatch, name='person', extra=()):
    human = Human(name=name, platform=system, task_interval=11, task_cluster_interval=12, tasks_per_cluster=13, extra=list(extra), workflows=[])
    split = SHELLS[system](run_page(CHOOSE, page, human.display).strip())
    if not re.search(r'[\s"\']', ''.join([name, *extra])):  # then a quote or a space in a word is a quote in the wrong place
        assert [word for words in split for word in words if re.search(r'[\s"\']', word)] == []
    assert any(word.startswith(SERVER + '/') for words in split for word in words), 'the server is not asked'
    programs = [[re.sub(r'[\\/]+', '/', word) for word in words] for words in split]
    named = {re.sub(r'^(file:|\$pwd/|\./)', '', word) for words in programs for word in words if any(part in word for part in name.split())}
    assert named - files(name, system) == set()
    assert [words[1:] for words in programs if words[0].lstrip('./') in [name + '/' + pip for pip in MADE if 'pip' in pip]] == [
        ['install', '-r', name + '/requirements.txt']]
    last = programs[-1]
    assert (last[0].lstrip('./'), last[1]) in [('%s/%s' % (name, python), name + '/human.py') for python in MADE if 'python' in python]
    assert read_options(split[-1][1:], monkeypatch) == dict(
        clustersize=13, taskinterval=11, taskgroupinterval=12, extra=list(extra))


needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


def test_subjects_are_found():
    assert len(PAGES) >= 1 and len(WORKERS) >= 1
    assert {page: {system for on, system in SYSTEMS if on == page} for page in PAGES} == {page: set(SHELLS) for page in PAGES}


@needs_node
@pytest.mark.parametrize('page, system', SYSTEMS)
def test_every_word_of_the_command_is_right(page, system, monkeypatch):
    """No quote is in the wrong place, only files that are there are named, and pip and human.py get the words that they understand."""
    check(page, system, monkeypatch)


@pytest.mark.parametrize('words', [['a'], ['a b', 'c'], ['a "b" c'], ['C:\\new\\', 'x'], ['C:\\a b\\', 'x'], ['a\\"', '\\\\"b c\\\\'], ['', 'x']], ids=str)
def test_windows_words_are_read_as_python_writes_them(words):
    assert _split_windows(subprocess.list2cmdline(words)) == words


@needs_node
@pytest.mark.parametrize('page, system', SYSTEMS)
def test_a_name_with_a_space_stays_together(page, system, monkeypatch):
    check(page, system, monkeypatch, name='two words')


@needs_node
@pytest.mark.parametrize('extra', [
    ['whoami'], ['echo c', 'echo d'], ['echo "a b"', 'echo c'], ["echo 'a b'"], ['echo $HOME `id` $(id)'], ['dir C:\\new\\'], ['dir "C:\\a b\\"', 'dir D:\\'],
    ['C:\\Windows\\System32\\notepad.exe C:\\Users\\me\\a.txt'], ['echo \u201ca b\u201d \u201ec\u201c \u2018d\u2019'],
], ids=' '.join)
@pytest.mark.parametrize('page, system', SYSTEMS)
def test_commands_arrive_as_they_were_written(page, system, extra, monkeypatch):
    check(page, system, monkeypatch, extra=extra)


@pytest.mark.parametrize('words', [
    ['whoami'], ['notepad', 'a b.txt', ''], ['C:\\Windows\\System32\\notepad.exe', 'C:\\Users\\me\\a.txt'], ['C:\\Program Files\\a.exe', '\\\\server\\a b\\', 'c'],
    ['/opt/a b/run', "it's", '"quoted"', '$HOME', '%PATH%', 'a\\ b', '~/c'],
], ids=' '.join)
@pytest.mark.parametrize('system', SHELLS)
@pytest.mark.parametrize('activity', WORKERS, ids=lambda file: file.stem)
def test_an_activity_starts_each_command_as_it_was_written(activity, system, words, monkeypatch):
    """The program that is started gets the words that somebody wrote in the way of the system. Nothing is started here: Windows is given one text,
    and Python makes that text of a list with list2cmdline."""
    for name, module in stand_ins().items():
        monkeypatch.setitem(sys.modules, name, module)
    work, started = importlib.import_module('plugins.human.pyhuman.app.workflows.' + activity.stem).load(), []
    is_windows = system == 'windows-psh'
    with monkeypatch.context() as patch:
        patch.setattr(sys, 'platform', PYTHON_NAMES.get(system, system))
        patch.setattr(subprocess, 'Popen', lambda args, **kwargs: started.append(args))
        work.action([(subprocess.list2cmdline if is_windows else shlex.join)(words), 'second'])
    if is_windows:
        started = [_split_windows(args if isinstance(args, str) else subprocess.list2cmdline(args)) for args in started]
    assert started == [words, ['second']]


@pytest.mark.parametrize('page', PAGES)
def test_page_says_which_activity_runs_the_commands(page):
    """It names each one that does as its list of activities does, and none that does not."""
    text = (PLUGIN / page).read_text(encoding='utf-8')
    descriptions = {file: read_texts(file, 'WORKFLOW_DESCRIPTION')[0] for file in WORKERS[0].parent.glob('[!_]*.py')}
    assert {file for file, description in descriptions.items() if '"%s"' % description in text} == set(WORKERS)


@needs_node
@pytest.mark.parametrize('names', ['aa', 'ab', 'aba', 'abb'])
@pytest.mark.parametrize('page', PAGES)
def test_page_lists_what_the_server_keeps(page, names):
    """After each build the page has the entries that a reload would bring, and shows the command of the human that was just built.
    run_page refuses an entry that is chosen before it is in its list."""
    kept, answers = dict(humans=[]), []
    for number, (name, system) in enumerate(zip(names, reversed(SHELLS))):
        human = Human(name=name, platform=system, task_interval=number, task_cluster_interval=1, tasks_per_cluster=1, extra=[], workflows=[])
        answers.append(human.store(kept).display)
    assert json.loads(run_page(BUILD, page, *answers)) == [[human.display for human in kept['humans']], run_page(CHOOSE, page, answers[-1])]


@needs_node
@pytest.mark.parametrize('secure', [True, False])
@pytest.mark.parametrize('page', PAGES)
def test_copy_is_offered_only_where_the_browser_allows_it(page, secure):
    offered = json.loads(run_page(COPY, page, secure))
    assert offered and set(offered) == {secure}


@needs_node
@pytest.mark.parametrize('is_built', [True, False], ids=['answer', 'refusal'])
@pytest.mark.parametrize('page', PAGES)
def test_two_quick_presses_build_one_human(page, is_built):
    """After the answer the next press builds another one. While the page waits for it, the button is off."""
    human = Human(name='any', platform='linux', task_interval=1, task_cluster_interval=1, tasks_per_cluster=1, extra=[], workflows=[])
    assert run_page(PRESS, page, human.display if is_built else None) == '2'
    assert 'v-on:click="generateHuman2()", :disabled="isGenerating"' in (PLUGIN / page).read_text(encoding='utf-8')


@needs_node
@pytest.mark.parametrize('page', PAGES)
def test_only_a_command_is_copied(page):
    human = Human(name='any', platform='linux', task_interval=1, task_cluster_interval=1, tasks_per_cluster=1, extra=[], workflows=[])
    copied, command = json.loads(run_page(CLIPBOARD, page, human.display))
    assert copied == [command] and command
    assert 'v-on:click="copyCommand()", :disabled="!commandBlock"' in (PLUGIN / page).read_text(encoding='utf-8')


@needs_node
@pytest.mark.parametrize('has_it', [False, True], ids=['asked before it was built', 'asked after'])
@pytest.mark.parametrize('page', PAGES)
def test_a_late_list_keeps_the_human_that_was_built(page, has_it):
    """The list can come later than the human that somebody builds, with it or without it. It stays chosen, and the command stays the one for it."""
    old, new = [Human(name=name, platform='linux', task_interval=1, task_cluster_interval=1, tasks_per_cluster=1, extra=[], workflows=[]).display
                for name in ('old', 'new')]
    names, chosen, command = json.loads(run_page(SLOW, page, new, [old, new] if has_it else [old]))
    assert (sorted(names), chosen, command) == (['new', 'old'], 'new', run_page(CHOOSE, page, new))
