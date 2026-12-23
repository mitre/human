"""Runs the real program and sends it a real signal at every line that it reaches while it works on its tasks.

test_human_security.py starts this file: stop_at_every_line.py <folder of the program> <name of the signal> <works or fails>
The last word says whether closing the browser works. For each line it prints how the program ended.
"""
import io
import json
import os
import random
import runpy
import signal
import subprocess
import sys
import time
import urllib.request
from types import ModuleType
from unittest.mock import DEFAULT, MagicMock

ROUNDS = 12  # each with other random choices; in every second one no page has the expected content
MANY_LINES = 1500  # after so many without a new one the round is over
WENT_ON = 99


class Answer(io.BytesIO):
    """An answer of a site, as urllib and requests give it."""
    def __init__(self, page):
        super().__init__(page.encode())
        self.text, self.content = page, page.encode()


def stand_ins():
    """The packages that the tasks need on the target. No browser and no other program is opened."""
    errors = ModuleType('selenium.common.exceptions')
    errors.WebDriverException = type('WebDriverException', (Exception,), {})
    errors.__getattr__ = lambda name: type(name, (errors.WebDriverException,), {})
    modules = {name: MagicMock() for name in (
        'bs4', 'lorem', 'lorem.text', 'pyautogui', 'selenium', 'selenium.webdriver', 'selenium.webdriver.chrome',
        'selenium.webdriver.chrome.service', 'selenium.webdriver.common', 'selenium.webdriver.common.action_chains',
        'selenium.webdriver.common.by', 'selenium.webdriver.common.keys', 'selenium.webdriver.support',
        'selenium.webdriver.support.ui', 'selenium.webdriver.support.wait', 'selenium.common', 'webdriver_manager',
        'webdriver_manager.chrome')}
    return dict(modules, **{errors.__name__: errors})


def show(modules, page, title='busy', links=()):
    """What every site answers, in the browser too. Without a page no site answers."""
    def answer(*args, **kwargs):
        if page is None:
            raise TimeoutError('timed out')
        return Answer(page)

    errors = modules['selenium.common.exceptions']
    browser = modules['selenium'].webdriver.Chrome.return_value
    browser.title = title
    browser.get.side_effect = errors.TimeoutException('timed out') if page is None else None
    browser.find_element.side_effect = None if links else errors.NoSuchElementException('no such element')
    browser.find_elements.return_value = list(links)
    modules['bs4'].BeautifulSoup.return_value.select.return_value = list(links)
    return answer


def run_until_a_new_line(program, stop, closing, number, known, tell):
    def close():
        tell('closed')
        if closing == 'fails':
            raise modules['selenium.common.exceptions'].WebDriverException('cannot close')

    def trace(frame, event, arg):
        if not frame.f_code.co_filename.startswith(program):
            return None
        if frame.f_code.co_name == 'emulation_loop' or lines:
            lines.append('%s:%d' % (os.path.basename(frame.f_code.co_filename), frame.f_lineno))
            if len(lines) > MANY_LINES:
                os._exit(0)
            if event == 'line' and lines[-1] not in known:
                sent.append(lines[-1])
                tell(lines[-1])
                os.kill(os.getpid(), stop)
        return trace

    lines, sent, modules, seed = [], [], stand_ins(), random.seed
    link = MagicMock()
    link.get.return_value = link.get_attribute.return_value = '/publications/a'
    answer = show(modules, '<html>busy</html>') if number % 2 else show(
        modules, '{"img": "https://imgs.xkcd.com/comics/a.png"}', 'Google', [link] * 3)
    chrome = modules['selenium'].webdriver.Chrome
    chrome.side_effect = lambda *args, **kwargs: tell('opened') and DEFAULT
    chrome.return_value.quit.side_effect = close
    sys.modules.update(modules, requests=MagicMock(get=answer, exceptions=MagicMock(RequestException=OSError)))
    urllib.request.urlopen = answer
    subprocess.Popen = os.startfile = MagicMock()
    time.sleep = lambda seconds: os._exit(WENT_ON) if sent else None
    random.seed = lambda: seed(number)
    signal.alarm(60)
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    sys.path.insert(0, program)
    sys.argv = ['human.py', '--clustersize', '2', '--taskinterval', '1', '--taskgroupinterval', '1', '--extra', 'a-program']
    sys.settrace(trace)
    runpy.run_path(os.path.join(program, 'human.py'), run_name='__main__')


def main(program, stop, closing):
    ends = {}
    for number in range(ROUNDS):
        while True:
            reader, writer = os.pipe()
            pid = os.fork()
            if not pid:
                run_until_a_new_line(program, getattr(signal, stop), closing, number, ends,
                                     lambda word, writer=writer: os.write(writer, (word + ' ').encode()))
                os._exit(WENT_ON)
            os.close(writer)
            with os.fdopen(reader) as told:
                words = told.read().split()
            status = os.waitpid(pid, 0)[1]
            new = [word for word in words if ':' in word]
            if not new:
                break
            is_closed = 'opened' not in words or 'closed' in words
            ends[new[0]] = 'ended' if status == 0 and is_closed else 'status %d, %s' % (status, ' '.join(words))
    print(json.dumps(ends))


if __name__ == '__main__':
    main(os.path.realpath(sys.argv[1]), *sys.argv[2:])
