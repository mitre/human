"""A page that somebody opens while the server is still starting: it asks again until it has everything, and says only once that something failed.

Node opens every page of this plugin and finds what it asks for by itself, so that a new question is checked as well.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

PAGES = sorted((Path(__file__).resolve().parents[1] / 'gui' / 'views').glob('*.vue'))

# Stands in for the browser, Magma and the server, and goes through the rounds. In a round with an x the server refuses everything, and in one with a -
# somebody leaves the page while the answers are on their way. Between two rounds the time of every timer comes. Prints for each round what the page
# asked, and its messages.
RUN = r"""
const [file, ...rounds] = process.argv.slice(1), source = require('fs').readFileSync(file, 'utf8');
const asked = [], told = [], opened = [], left = [], timers = new Set(), nothing = () => {}, soon = setTimeout;
let round = 0, isLeft = false;
const wait = async () => { for (let turn = 0; turn < 9; turn += 1) await new Promise((done) => soon(done)); };
const start = (stays) => (run) => { const timer = { run, stays }; timers.add(timer); return timer; };
const stop = (timer) => timers.delete(timer);
Object.assign(globalThis, { setTimeout: start(false), setInterval: start(true), clearTimeout: stop, clearInterval: stop });
// A list that also has the fields of the answers that are no list
const answer = () => Object.assign([], { badges: [], certificates: [], logos: [], report_sections: [], tactics: {}, hosts: [], red_ops: [], blue_ops: [] });
const ask = async (address) => {
  const refuses = rounds[round].includes('x');
  asked[round].push(address);
  await new Promise((done) => soon(done));
  if (refuses) throw new Error('refused');
  return { data: answer() };
};
const $api = { get: ask, post: ask };
const say = (text) => told[round].push(text);
// A store of Magma, such as useAgentStore(). getAgents() asks for the agents, says a failure itself unless it is told not to, and keeps it in agentsError
const store = new Proxy({}, { get: (known, name) => (/^get[A-Z]/.test(name) ? async (_, { isSilent = false } = {}) => {
  const list = name[3].toLowerCase() + name.slice(4);
  known[`${list}Error`] = await ask(list).then(() => null, (error) => error);
  if (known[`${list}Error`] && !isSilent) say(list);
} : known[name]) });
const element = () => ({ setAttribute: nothing, click: nothing, remove: nothing, appendChild: nothing });
Object.assign(globalThis, {
  document: {
    createElement: element, createTextNode: (text) => text, getElementById: nothing, querySelector: nothing, querySelectorAll: () => [], head: element(), body: element(),
  },
  window: { location: {}, addEventListener: nothing, removeEventListener: nothing },
  localStorage: { getItem: () => JSON.stringify({ selectedCert: 'one' }), setItem: nothing }, // what the page of the training keeps in the browser
});
console.error = nothing;
const known = new Proxy({
  ref: (value) => ({ value }), reactive: (value) => value, inject: () => $api, onMounted: (run) => opened.push(run), onBeforeUnmount: (run) => left.push(run),
  nextTick: () => Promise.resolve(), toast: ({ message }) => say(message), storeToRefs: (from) => new Proxy({}, { get: (_, name) => ({ get value() { return from[name]; } }) }),
}, { get: (all, name) => all[name] ?? (/^use\w+Store$/.test(name) ? () => store : nothing) });
const read = (kind) => (source.match(kind)?.[1] ?? '').replace(/^import\s*{([^}]*)}\s*from.*$/gm, (_, names) => `const {${names.replace(/ as /g, ': ')}} = known;`);
(async () => {
  asked[0] = [];
  told[0] = [];
  new Function('known', read(/<script setup>([\s\S]*?)<\/script>/))(known);
  const component = new Function('known', read(/<script>([\s\S]*?)<\/script>/).replace('export default', 'return'))(known);
  if (component) {
    const page = { ...component.data(), $api, $refs: new Proxy({}, { get: () => (isLeft ? undefined : {}) }) };
    for (const [name, method] of Object.entries(component.methods)) page[name] = method.bind(page);
    for (const [, name] of source.matchAll(/this\.(_\w+) = /g)) page[name] = null; // what the page keeps, but does not draw
    Object.preventExtensions(page); // it draws anew only for what is in its data from the start
    opened.push(() => component.created?.call(page), () => component.mounted?.call(page));
    left.push(() => component.beforeUnmount?.call(page));
  }
  opened.forEach((run) => run());
  for (; round < rounds.length; round += 1) {
    if (round) {
      asked[round] = [];
      told[round] = [];
      for (const timer of [...timers]) { if (!timer.stays) stop(timer); timer.run(); }
    }
    if (rounds[round].includes('-')) { isLeft = true; left.forEach((run) => run()); }
    await wait();
  }
  console.log(JSON.stringify([asked, told]));
})();
"""

each_page = pytest.mark.parametrize('page', PAGES, ids=lambda page: page.name)
needs_node = pytest.mark.skipif(not shutil.which('node'), reason='needs node')


def _open(page, rounds):
    """-> What the page asked in each round, and its messages in each round"""
    done = subprocess.run(['node', '-e', RUN, str(page), *rounds.split()], capture_output=True, text=True, timeout=60)
    assert done.stderr == '', done.stderr
    return json.loads(done.stdout)


@needs_node
@each_page
def test_page_starts_again_when_the_server_answers(page):
    """Nobody has to load it anew. Later it asks for as little as when everything came at once."""
    (at_once, *_, usual), told = _open(page, '. . .')
    asked, told_late = _open(page, 'x x x . . .')
    assert set(usual) < set(at_once) and told == [[], [], []]
    assert (sorted(asked[3]), asked[5]) == (sorted(at_once), usual)
    assert [questions for questions in asked if len(questions) != len(set(questions))] == [], 'one question about each thing is enough'

    messages = sum(told_late, [])
    assert messages and len(messages) == len(set(messages)), 'it says each failure once'


@needs_node
@each_page
@pytest.mark.parametrize('rounds', ['- . .', 'x- . .', '. - . .', 'x x- . .', 'x - . .'])
def test_page_asks_for_nothing_after_it_was_left(page, rounds):
    asked, _ = _open(page, rounds)
    assert asked[0] and asked[-2:] == [[], []]
