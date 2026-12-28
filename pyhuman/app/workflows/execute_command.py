import shlex
import subprocess
import sys

from ..utility.base_workflow import BaseWorkflow


WORKFLOW_NAME = 'ExecuteCommand'
WORKFLOW_DESCRIPTION = 'Execute custom commands'


def load():
    return ExecuteCommand()


class ExecuteCommand(BaseWorkflow):

    def __init__(self):
        super().__init__(name=WORKFLOW_NAME, description=WORKFLOW_DESCRIPTION)

    @staticmethod
    def action(extra=None):
        for c in extra:
            # A Windows program splits its command itself, and a backslash is part of a path there
            subprocess.Popen(c if sys.platform == 'win32' else shlex.split(c))
