"""The command that the page shows starts the human that was built, on each system that the page offers.

Node makes the command with the script of the page. Here it is split as the shell of the system does, but nothing in it runs.
These tests need Caldera: run them from its folder, with the plugin in plugins/human.
"""
import argparse
import json
import re
import runpy
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from plugins.human.app.c_human import Human

PLUGIN = Path(__file__).resolve().parents[1]
PROGRAM = PLUGIN / 'pyhuman'
PAGES = [str(file.relative_to(PLUGIN)) for file in sorted(PLUGIN.rglob('*')) if file.suffix in ('.vue', '.html')
         and 'commandBlock' in file.read_text(encoding='utf-8')]
SYSTEMS = [(page, system) for page in PAGES
           for system in re.findall(r'option[ (]value="([\w-]+)"', (PLUGIN / page).read_text(encoding='utf-8'))]

# Stands in for the browser: the page has one human, and it is chosen
RUN = r"""
const [page, human] = process.argv.slice(1);
const script = [...require('fs').readFileSync(page, 'utf8').matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1)[1]
  .replace(/^import .*$/gm, '').replace('export default', 'return').replace(/^\s*function (\w+)\(\)/, 'return $1(); function $1()');
const component = new Function(script)();
const shown = { ...component, ...component.methods, ...component.data?.(), humans: [JSON.parse(human)], selectedHuman: 0, serverIp: 'http://caldera:8888' };
shown.renderCommandBlock();
console.log(shown.commandBlock);
"""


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
    """The words of each program that PowerShell starts. Start-Process hands over one text, which the program splits itself."""
    words = re.compile(r'''\s*(?:([;,()])|"((?:[^"`]|`.|"")*)"|'((?:[^']|\'\')*)'|((?:[^\s;,()"'`]|`.|"(?:[^"`]|`.|"")*"|'[^']*')+))''')
    programs, at, command = [[]], 0, command.strip()
    while at < len(command):
        found = words.match(command, at)
        assert found, 'a quote is not closed: ' + command[at:]
        at, (sign, double, single, bare) = found.end(), found.groups()
        if sign == ';':
            programs.append([])
        elif double is not None:
            programs[-1].append(re.sub(r'`(.)|"(")', r'\1\2', double))
        elif not sign:
            programs[-1].append(single.replace("''", "'") if single is not None else bare)
    return [_started(words) if words[:1] == ['Start-Process'] else words for words in programs]


def _started(words):
    given = dict(zip(words[1:], words[2:]))
    # As a Windows program does: only the double quote groups words, and a backslash before it takes its meaning away
    parts = re.findall(r'(?:\\"|"(?:\\"|[^"])*(?:"|$)|[^\s"])+', given['-ArgumentList'])
    return [given['-FilePath'], *(re.sub(r'(\\?)"', lambda quote: '"' if quote[1] else '', part) for part in parts)]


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
    done = subprocess.run(['node', '-e', RUN, str(PLUGIN / page), json.dumps(human.display)], capture_output=True, text=True, timeout=60)
    assert done.stderr == ''
    programs = [[re.sub(r'[\\/]+', '/', word) for word in words] for words in SHELLS[system](done.stdout)]
    named = {re.sub(r'^(file:|\$pwd/|\./)', '', word) for words in programs for word in words if any(part in word for part in name.split())}
    assert named - files(name, system) == set()
    last = programs[-1]
    assert (last[0].lstrip('./'), last[1]) in [('%s/%s' % (name, python), name + '/human.py') for python in MADE if 'python' in python]
    assert read_options(SHELLS[system](done.stdout)[-1][1:], monkeypatch) == dict(
        clustersize=13, taskinterval=11, taskgroupinterval=12, extra=list(extra))


needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


def test_subjects_are_found():
    assert len(PAGES) >= 2
    assert {page: {system for on, system in SYSTEMS if on == page} for page in PAGES} == {page: set(SHELLS) for page in PAGES}


@needs_node
@pytest.mark.parametrize('page, system', SYSTEMS)
def test_every_word_of_the_command_is_right(page, system, monkeypatch):
    """The command names only files that are there, and human.py understands its options."""
    check(page, system, monkeypatch)


@needs_node
@pytest.mark.parametrize('human', [dict(name='two words'), dict(extra=['echo "a b"', 'echo c'])], ids=['a name with a space', 'commands'])
@pytest.mark.parametrize('page, system', [
    pytest.param(page, system, marks=[pytest.mark.xfail(raises=AssertionError, strict=True, reason='the words get no quotes of their own')]
                 if system == 'windows-psh' else []) for page, system in SYSTEMS])
def test_quotes_keep_words_together(page, system, human, monkeypatch):
    check(page, system, monkeypatch, **human)
