"""The fields of the page are wide enough in the smallest window, where a field gets no more room than its rule says."""
import re
from pathlib import Path

import pytest

PAGES = sorted((Path(__file__).resolve().parents[1] / 'gui' / 'views').glob('*.vue'))
# Measured in Chrome with the letters of Magma, in em of the page: how wide a letter is, and what a closed list needs beside its words for its arrow
LETTER = 0.37
ARROW = 2.9


@pytest.mark.parametrize('page', PAGES, ids=lambda page: page.name)
def test_a_closed_list_shows_its_first_words_whole(page):
    """They say what the list is for. A list that is closed cuts what has no room, without three dots."""
    text = page.read_text(encoding='utf-8')
    room = min(float(least) for least in re.findall(r'^\.fields {[^}]*minmax\(([\d.]+)em, 1fr\);', text, re.MULTILINE))
    words = [option.strip() for option in re.findall(r'\bselect[\w#-]*\([^\n]*\n +option\((?:[^()"]|"[^"]*")*\) (.*)', text)]
    assert len(words) == len(re.findall(r'\bselect[\w#-]*\(', text)) >= 2
    assert [option for option in words if LETTER * len(option) + ARROW > room] == []
