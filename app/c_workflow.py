from app.utility.base_object import BaseObject


class Workflow(BaseObject):
    """An activity that a human can do, such as a search in the browser: its name, description and the file of its code."""

    @property
    def display(self):
        return self.clean(dict(name=self.name, description=self.description, file=self.file))

    @property
    def unique(self):
        return self.hash('%s' % self.name)

    def __init__(self, name, description, file):
        super().__init__()
        self.name = name
        self.description = description
        self.file = file

    def store(self, ram):
        """Add this workflow to the stored ones, or give the stored one with the same name its description and file.

        :param ram: stored objects by kind
        :return: the stored workflow
        """
        existing = self.retrieve(ram['workflows'], self.unique)
        if not existing:
            ram['workflows'].append(self)
            return self.retrieve(ram['workflows'], self.unique)
        existing.update('description', self.description)
        existing.update('file', self.file)
        return existing
