from app.utility.base_world import BaseWorld
from plugins.human.app.human_api import HumanApi
from plugins.human.app.human_svc import HumanService

name = 'Human'
description = 'Emulate human behavior on a system'
address = None
access = BaseWorld.Access.APP


async def enable(services):
    """Read the workflows and add the routes of the Human page to the server. services holds the services of Caldera by name."""
    app = services.get('app_svc').application
    await services.get('data_svc').apply('humans')
    await services.get('data_svc').apply('workflows')
    human_svc = HumanService(services=services)
    await human_svc.load_available_workflows()
    human_api = HumanApi(services=services, human_svc=human_svc)
    app.router.add_route('GET', '/api/v2/plugins/human/workflows', human_api.human_workflows)
    app.router.add_route('GET', '/api/v2/plugins/human/humans', human_api.human_humans)
    app.router.add_route('POST', '/api/v2/plugins/human/humans', human_api.create_human)
