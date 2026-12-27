"""What every page of this plugin has to do. The test reads the pages, so that a new form, window or button is checked as well."""
import re
from pathlib import Path

import pytest

PAGES = sorted((Path(__file__).resolve().parents[1] / 'gui' / 'views').glob('*.vue'))
# A tag of pug with its classes and its attributes, also when they stand on several lines
TAG = re.compile(r'^ *(?=[\w.#])((?:[a-z][\w-]*)?(?:[.#][\w-]+)*)(?:\(((?:[^()"]|"[^"]*")*)\))?', re.MULTILINE)
ATTRIBUTE = re.compile(r'([:@\w.-]+)(?:="([^"]*)")?')
# A browser takes these with the keyboard by itself
KEYBOARD = ('button', 'input', 'select', 'textarea', 'summary')

each_page = pytest.mark.parametrize('page', PAGES, ids=lambda page: page.name)


def _read(page):
    """The program of the page, and its tags in their order: the name with the classes, and the attributes."""
    code, _, template = page.read_text(encoding='utf-8').partition('<template')
    tags = []
    for name, attributes in TAG.findall(template.partition('</template>')[0]):
        attributes = {re.sub('^v-on:', '@', re.sub('^v-bind:', ':', key)): value for key, value in ATTRIBUTE.findall(attributes)}
        tags.append((re.split('[.#]', name), attributes))
    return code, tags


def test_pages_were_found():
    assert PAGES and all(len(_read(page)[1]) >= 10 for page in PAGES)


@each_page
def test_enter_in_a_field_does_not_load_the_page_anew(page):
    """A form that nobody takes care of is sent by the browser: the page starts again, and what was typed is gone."""
    assert [attributes for (tag, *_), attributes in _read(page)[1] if tag == 'form' and '@submit.prevent' not in attributes] == []


@each_page
def test_a_window_works_with_the_keyboard(page):
    """useDialog() of Magma closes it with Escape and keeps the keyboard in it. A screen reader is told that it is a window."""
    code, tags = _read(page)
    dialogs = [re.sub(r'\bthis\.|\.value\b', '', call) for call in re.findall(r'^ *useDialog\((.*)\);$', code, re.MULTILINE)]
    condition, windows = '', 0
    for names, attributes in tags:
        shown = re.search(r"'is-active': ([\w.]+) }", attributes.get(':class', ''))
        condition = shown[1] if shown else attributes.get('v-if', condition) if 'modal-card' not in names else condition
        if 'modal-card' in names:
            windows += 1
            assert (attributes.get('role'), attributes.get('aria-modal')) == ('dialog', 'true')
            assert attributes.get('aria-label') or attributes.get(':aria-label')
            assert [call.count(condition) for call in dialogs if re.search(rf'\b{attributes["ref"]}\b', call)] == [2], 'one call asks whether it is open and closes it'
    assert len(dialogs) == windows


@each_page
def test_everything_that_takes_a_click_can_be_reached_with_the_keyboard(page):
    """The Tab key skips a link without an address and every plain part of the page. The dark part around a window has the button in it."""
    clicked = [(tag or 'div', names, attributes) for (tag, *names), attributes in _read(page)[1] if '@click' in attributes and 'modal-background' not in names]
    assert [attributes['@click'] for tag, _, attributes in clicked if tag not in KEYBOARD and not {'href', ':href'} & set(attributes) and not (
        attributes.get('role') == 'button' and attributes.get('tabindex') == '0'
        and attributes.get('@keydown.enter.prevent') == attributes.get('@keydown.space.prevent') == attributes['@click'])] == []


@each_page
def test_a_repeated_question_ends_with_the_page(page):
    code, _ = _read(page)
    assert 'setInterval(' not in code or re.search(r'(beforeUnmount\(\) {|onBeforeUnmount\()[^}]*clearInterval\(', code)
