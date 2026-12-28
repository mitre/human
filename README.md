# Caldera Plugin: Human

Plugin supplying Caldera with human emulation capabilities.

## Overview

The Human plugin allows you to build “humans” that will perform user actions on a target system as a means to obfuscate red actions by Caldera. Each human is built for a specific operating system and leverages the Chrome browser along with other native OS applications to perform a variety of tasks. Additionally, these humans can have various aspects of their behavior “tuned” to add randomization to the behaviors on the target system.

## Requirements

### Caldera Server
* The Python packages of the core framework

Human comes with Caldera. Stop Caldera, add `- human` to the `plugins` list in `conf/local.yml` (`conf/default.yml` before the first start and with `--insecure`), and start Caldera again. The server log then lists the Python packages that each activity uses on the target machine.

The [dependency installer](https://github.com/apache/caldera#install-packages-only-for-the-plugins-you-use) of Caldera leaves the packages of this plugin out of the server with `--skip-requirements human`.

### Target Machine 
* Linux, MacOS, or Windows (with Powershell)
* Python3
* Python package `virtualenv`
* Google Chrome
* Apache OpenOffice 4 on Windows, for the OpenOffice activities
* Internet access, for the Python packages

The command that starts a human installs the packages from `pyhuman/requirements.txt` on the target machine. The archive and the folder of the human stay there until you delete them.

### Adding an Activity
1. Put the file in `pyhuman/app/workflows`. Like the other files there, it has the texts `WORKFLOW_NAME` and `WORKFLOW_DESCRIPTION` at the top level, for example `WORKFLOW_NAME = 'ListFiles'`, and a function `load()` that returns the activity.
2. Add the packages that the activity imports to `pyhuman/requirements.txt`, under their pip names (`beautifulsoup4` for `bs4`).
3. Start Caldera again. The server log names each file with an error.

## Further Reading
*   [Step by step instructions for setting up & using the Human Plugin](https://github.com/mitre/human/wiki)

*   [Read more about the Human Plugin](https://caldera.readthedocs.io/en/latest/Plugin-library.html?#human)
