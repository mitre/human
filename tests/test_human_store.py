from plugins.human.app.c_human import Human


def _human(platform, extra, workflows):
    return Human(name='bob', platform=platform, task_interval=10, task_cluster_interval=500, tasks_per_cluster=5,
                 extra=extra, workflows=workflows)


def test_building_a_human_again_updates_its_settings():
    ram = dict(humans=[])
    _human('linux', ['whoami'], ['browse']).store(ram)
    stored = _human('windows-psh', [], ['shell']).store(ram)
    assert ram['humans'] == [stored]
    assert (stored.platform, stored.extra, stored.workflows) == ('windows-psh', [], ['shell'])
