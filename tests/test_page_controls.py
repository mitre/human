"""What every page of this plugin has to do. The test reads the pages, so that a new form, window or button is checked as well."""
import itertools
import re
from pathlib import Path

import pytest

PAGES = sorted((Path(__file__).resolve().parents[1] / 'gui' / 'views').glob('*.vue'))
# A tag of pug with its classes and its attributes, also when they stand on several lines
TAG = re.compile(r'^( *)(?=[\w.#])((?:[a-z][\w-]*)?(?:[.#][\w-]+)*)(?:\(((?:[^()"]|"[^"]*")*)\))?', re.MULTILINE)
ATTRIBUTE = re.compile(r'([:@\w.-]+)(?:="([^"]*)")?')
# A browser takes these with the keyboard by itself
KEYBOARD = ('button', 'input', 'select', 'textarea', 'summary')

each_page = pytest.mark.parametrize('page', PAGES, ids=lambda page: page.name)


def _read(page):
    """The program of the page, and its tags in their order: how deep it stands, its name, its classes and its attributes."""
    code, _, template = page.read_text(encoding='utf-8').partition('<template')
    tags = []
    for before, name, attributes in TAG.findall(template.partition('</template>')[0]):
        attributes = {re.sub('^v-on:', '@', re.sub('^v-bind:', ':', key)): value for key, value in ATTRIBUTE.findall(attributes)}
        tag, *classes = re.split('[.#]', name)
        tags.append((len(before), tag or 'div', classes, attributes))
    return code, tags


def _press(attributes):
    """What a click does, also one with a modifier such as .stop. None when nobody listens to it."""
    return next((value for name, value in attributes.items() if re.match(r'@click(\.|$)', name)), None)


def _inside(tags, place):
    """The tags inside the one at this place."""
    return list(itertools.takewhile(lambda entry: entry[0] > tags[place][0], tags[place + 1:]))


def _mouse_only(tags):
    """What the clicks do that no key can do instead."""
    missed = []
    for place, (_, tag, classes, attributes) in enumerate(tags):
        press = _press(attributes)
        if press is None or tag in KEYBOARD or {'href', ':href'} & set(attributes) or 'modal-background' in classes:
            continue
        if attributes.get('v-pressable', 'false') != 'false':
            continue  # Magma takes care of the keys: src/utils/pressable.js
        if any(name == 'button' and _press(others) is None for _, name, _, others in _inside(tags, place)):
            continue  # a press of this button is a click on what is around it as well
        presses = [attributes.get(f'@keydown.{key}.prevent') for key in ('enter', 'space')]
        if (attributes.get('role'), attributes.get('tabindex'), *presses) != ('button', '0', press, press):
            missed.append(press)
    return missed


def _still_running(code):
    """The timers that go on after somebody has left the page: nobody ends them there by their name, or they have none."""
    ends = ''.join(re.findall(r'(?:beforeUnmount\(\) {|onBeforeUnmount\()[^}]*', code))
    return [name for name in re.findall(r'(?:([\w.]+) = )?setInterval\(', code) if not name or f'clearInterval({name})' not in ends]


def test_pages_were_found():
    assert PAGES and all(len(_read(page)[1]) >= 10 for page in PAGES)


@each_page
def test_enter_in_a_field_does_not_load_the_page_anew(page):
    """A form that nobody takes care of is sent by the browser: the page starts again, and what was typed is gone."""
    assert [attributes for _, tag, _, attributes in _read(page)[1] if tag == 'form' and '@submit.prevent' not in attributes] == []


@each_page
def test_a_window_works_with_the_keyboard(page):
    """useDialog() of Magma closes it with Escape and keeps the keyboard in it. A screen reader is told that it is a window."""
    code, tags = _read(page)
    dialogs = [re.sub(r'\bthis\.|\.value\b', '', call) for call in re.findall(r'^ *useDialog\((.*)\);$', code, re.MULTILINE)]
    condition, windows = '', 0
    for _, _, classes, attributes in tags:
        shown = re.search(r"'is-active': ([\w.]+) }", attributes.get(':class', ''))
        condition = shown[1] if shown else attributes.get('v-if', condition) if 'modal-card' not in classes else condition
        if 'modal-card' in classes:
            windows += 1
            assert (attributes.get('role'), attributes.get('aria-modal')) == ('dialog', 'true')
            assert attributes.get('aria-label') or attributes.get(':aria-label')
            assert [call.count(condition) for call in dialogs if re.search(rf'\b{attributes["ref"]}\b', call)] == [2], 'one call asks whether it is open and closes it'
    assert len(dialogs) == windows
    assert not windows or re.search(r'^import {[^}]*\buseDialog\b[^}]*} from "@/utils/dialog"', code, re.MULTILINE)


@each_page
def test_everything_that_takes_a_click_can_be_reached_with_the_keyboard(page):
    """The Tab key skips a link without an address and every plain part of the page. The dark part around a window has the button in it."""
    assert _mouse_only(_read(page)[1]) == []


KEYS = 'role="button" tabindex="0" @keydown.enter.prevent="go()"'


@pytest.mark.parametrize('line, is_reached', [
    ('button(@click="go()")', True), ('a(href="/there" @click="go()")', True), ('a(@click="go()")', False), ('.card(@click.stop="go()")', False),
    ('.card(v-pressable @click="go()")', True), ('.card(v-pressable="canGo" @click="go()")', True), ('.card(v-pressable="false" @click="go()")', False),
    (f'.card({KEYS} @keydown.space.prevent="go()" @click="go()")', True), (f'.card({KEYS} @click="go()")', False),
])
def test_what_the_keyboard_reaches_is_known(tmp_path, line, is_reached):
    page = tmp_path / 'page.vue'
    page.write_text(f'<template lang="pug">\n{line} Go\n</template>\n', encoding='utf-8')
    assert _mouse_only(_read(page)[1]) == ([] if is_reached else ['go()'])


def _idle(tags):
    """The buttons that do nothing: no click of their own, no form that they send, and nothing around them that takes the click."""
    idle = []
    for place, (depth, tag, _, attributes) in enumerate(tags):
        if tag != 'button' or _press(attributes) is not None or attributes.get('type') in ('submit', 'reset'):
            continue
        around, level = [], depth
        for other in reversed(tags[:place]):
            if other[0] < level:
                around.append(other)
                level = other[0]
        in_form = 'type' not in attributes and any(name == 'form' for _, name, _, _ in around)
        if not in_form and all(_press(others) is None for _, _, _, others in around):
            idle.append(attributes)
    return idle


@each_page
def test_every_button_does_something(page):
    assert _idle(_read(page)[1]) == []


@pytest.mark.parametrize('lines, number', [
    (['button Save'], 1), (['button(type="button") Save'], 1), (['button(@click="save()") Save'], 0), (['button(@click.stop="save()") Save'], 0),
    (['form(@submit.prevent="save()")', '  button Save'], 0), (['form(@submit.prevent="save()")', '  button(type="button") Save'], 1),
    (['.box(@click="open()")', '  button(type="button") Open'], 0), (['.box(@click="open()") Open', 'button(type="button") Save'], 1)])
def test_a_button_without_a_use_is_known(tmp_path, lines, number):
    page = tmp_path / 'page.vue'
    page.write_text('<template lang="pug">\ndiv\n%s\n</template>\n' % '\n'.join('  ' + line for line in lines), encoding='utf-8')
    assert len(_idle(_read(page)[1])) == number


@each_page
def test_a_button_holds_nothing_else_to_press(page):
    """One press would then do two things, or only the part in the middle would do something."""
    _, tags = _read(page)
    for place, (_, tag, *_) in enumerate(tags):
        if tag == 'button':
            assert [name for _, name, *_ in _inside(tags, place) if name in (*KEYBOARD, 'a', 'label')] == []


@each_page
def test_a_repeated_question_ends_with_the_page(page):
    assert _still_running(_read(page)[0]) == []


@pytest.mark.parametrize('ends, running', [
    ('clearInterval(this.one); clearInterval(two);', []), ('clearInterval(this.one);', ['two']), ('clearInterval(two); clearInterval(two);', ['this.one']),
])
def test_every_timer_needs_an_end_of_its_own(ends, running):
    code = 'this.one = setInterval(ask, 3000); const two = setInterval(ask, 5000);\n'
    assert _still_running(f'{code} beforeUnmount() {{ {ends} }}') == running == _still_running(f'{code} onBeforeUnmount(() => {{ {ends} }});')
    assert _still_running(f'setInterval(ask, 3000); beforeUnmount() {{ {ends} }}') == ['']
