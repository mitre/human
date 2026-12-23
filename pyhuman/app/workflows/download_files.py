import http.client
import os
import urllib.request
import json
import random
import requests
from bs4 import BeautifulSoup
from random import choice
from time import sleep

from ..utility.base_workflow import BaseWorkflow


WORKFLOW_NAME = 'DownloadFiles'
WORKFLOW_DESCRIPTION = 'Download files'

DEFAULT_INPUT_WAIT_TIME = 2
DEFAULT_TIMEOUT = 30


def load():
    return DownloadFiles()


class DownloadFiles(BaseWorkflow):

    def __init__(self, input_wait_time=DEFAULT_INPUT_WAIT_TIME):
        super().__init__(name=WORKFLOW_NAME, description=WORKFLOW_DESCRIPTION)
        self.input_wait_time = input_wait_time

    def action(self, extra=None):
        self._download_files()


    """ PRIVATE """

    def _download_files(self):
        random_function_selector = [self._download_xkcd, self._download_wikipedia, self._download_nist]
        directory = os.path.join(os.path.expanduser("~"), "Downloads")
        try:
            random.choice(random_function_selector)(directory)
        except (OSError, http.client.HTTPException) as error:  # an OSError is also what an answer that takes too long raises
            print(f"Error downloading a file: {error}")
        sleep(self.input_wait_time)

    def _download_wikipedia(self, directory):
        url = "https://en.wikipedia.org/wiki/Special:Random"
        try:
            request = requests.get(url, verify=True, timeout=30)
        except (urllib.error.URLError, requests.exceptions.RequestException):
            return
        file_name = "wiki" + str(random.randint(1, 100000)) + ".html"
        open(os.path.join(directory, file_name), 'wb').write(request.content)

    def _download_xkcd(self, directory):
        xkcd_url = "https://xkcd.com/" + str(random.randint(1, 1000)) + "/info.0.json"
        try:
            request = urllib.request.urlopen(xkcd_url, timeout=30)
        except urllib.error.URLError:
            return
        pic_url = json.load(request)['img']
        pic_name = pic_url.split("https://imgs.xkcd.com/comics/", 1)[1]
        self._save(pic_url, os.path.join(directory, pic_name))

    def _download_nist(self, directory):
        # Get random page of NIST search results
        nist_search_url = "https://www.nist.gov/publications/search?k=&t=&a=&ps=All&n=&d[min]=&d[max]=&page=" + str(random.randint(1, 2000))
        nist_search_request = requests.get(nist_search_url, timeout=30).text
        nist_search_soup = BeautifulSoup(nist_search_request, features="lxml")
        publications_links = (nist_search_soup.select('a[href^="/publications"]'))

        # Download random publication from the NIST search page
        random_publication = choice(publications_links[1:])
        publication_url = "https://www.nist.gov" + random_publication.get('href')
        publication_page_text = requests.get(publication_url, timeout=30).text
        publication_page_soup = BeautifulSoup(publication_page_text, features="lxml")
        publication_download_link = publication_page_soup.find('a', href=True, text='Local Download')
        if publication_download_link is not None:
            file_url = (publication_download_link.get('href'))
            file_name = publication_url.split("https://www.nist.gov/publications/", 1)[1] + ".pdf"
            self._save(file_url, os.path.join(directory, file_name))

    @staticmethod
    def _save(url, path):
        with urllib.request.urlopen(url, timeout=DEFAULT_TIMEOUT) as answer:
            content = answer.read()
        with open(path, 'wb') as f:
            f.write(content)
