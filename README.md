# Caldera Plugin: Human

Plugin supplying Caldera with human emulation capabilities.

## Overview

The Human plugin allows you to build “humans” that will perform user actions on a target system as a means to obfuscate red actions by Caldera. Each human is built for a specific operating system and leverages the Chrome browser along with other native OS applications to perform a variety of tasks. Additionally, these humans can have various aspects of their behavior “tuned” to add randomization to the behaviors on the target system.

## Requirements

### Caldera Server
No additional Python packages are required on the Caldera server. It reads the names of the activities from their files and does not run them. When the server starts, its log says which packages each activity needs on the target machine, under the names that the activity imports.

### Target Machine 
* Linux, MacOS, or Windows (with Powershell)
* Python3
* Python package `virtualenv`
* Google Chrome

The command that starts a human also installs the Python packages of its activities on the target machine, from `pyhuman/requirements.txt`.

### Adding an Activity
Put the file in `pyhuman/app/workflows`. It has to give `WORKFLOW_NAME` and `WORKFLOW_DESCRIPTION` a plain text at the top level, for example `WORKFLOW_NAME = 'ListFiles'`. The server names a file that it cannot read in its log. Add the packages that the activity imports to `pyhuman/requirements.txt`, under the names that pip uses. Such a name can differ from the one in the import and in the log: `bs4` is `beautifulsoup4` for pip.

## Further Reading
*   [Step by step instructions for setting up & using the Human Plugin](https://github.com/mitre/human/wiki)

*   [Read more about the Human Plugin](https://caldera.readthedocs.io/en/latest/Plugin-library.html?#human)
