import os

import pytest

PLUGIN_DIR = os.path.join(os.path.dirname(__file__), '..')
DEPLOY_COMMAND_FILES = [
    os.path.join('gui', 'views', 'human.vue'),
    os.path.join('templates', 'human.html'),
]


class TestWindowsDeployCommand:
    """Checks on the PowerShell command the plugin gives out to start a human."""

    @pytest.mark.parametrize('relative_path', DEPLOY_COMMAND_FILES)
    def test_script_path_has_no_stray_quote(self, relative_path):
        """A single quote inside -ArgumentList "..." becomes part of the file name python is asked to run."""
        with open(os.path.join(PLUGIN_DIR, relative_path), 'r', encoding='utf-8') as f:
            source = f.read()
        windows_command = source.split('case "windows-psh":')[1].split('break;')[0]
        assert "human.py'" not in windows_command
        assert '/human.py --clustersize ' in windows_command
