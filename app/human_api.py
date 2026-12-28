import marshmallow as ma
from aiohttp import web

from app.api.v2.responses import JsonHttpInternalServerError
from app.service.auth_svc import for_all_public_methods, check_authorization


class NewHumanSchema(ma.Schema):
    """What a request for a new human holds."""
    name = ma.fields.String(required=True)
    platform = ma.fields.String(required=True)
    tasks = ma.fields.List(ma.fields.String(), required=True)
    task_interval = ma.fields.Integer(required=True)
    task_count = ma.fields.Integer(required=True)
    task_cluster_interval = ma.fields.Integer(required=True)
    extra = ma.fields.List(ma.fields.String())


@for_all_public_methods(check_authorization)
class HumanApi:
    """The routes of the Human page: the workflows, the built humans, and building one. The decorator checks the login for each public method."""

    def __init__(self, services, human_svc):
        self.auth_svc = services.get('auth_svc')
        self.data_svc = services.get('data_svc')
        self.human_svc = human_svc

    async def human_workflows(self, request):
        return web.json_response([w.display for w in await self.data_svc.locate('workflows')])

    async def human_humans(self, request):
        return web.json_response([h.display for h in await self.data_svc.locate('humans')])

    async def create_human(self, request):
        """Builds the human that the body describes. It takes the place of an earlier one with the same name."""
        human = await self.human_svc.build_human(NewHumanSchema().load(await request.json()))
        if human is None:
            raise JsonHttpInternalServerError('The human was not built. The log of the server says why.')
        return web.json_response(human)
