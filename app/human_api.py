from aiohttp_jinja2 import template, web

from app.service.auth_svc import for_all_public_methods, check_authorization


@for_all_public_methods(check_authorization)
class HumanApi:

    def __init__(self, services, human_svc):
        self.auth_svc = services.get('auth_svc')
        self.data_svc = services.get('data_svc')
        self.human_svc = human_svc

    @template('human.html')
    async def splash(self, request):
        return dict()

    async def human_workflows(self, request):
        return web.json_response([w.display for w in await self.data_svc.locate('workflows')])

    async def human_humans(self, request):
        return web.json_response([h.display for h in await self.data_svc.locate('humans')])

    async def rest_api(self, request):
        """Takes the name of a function as index and what it needs -> its answer, or an error with the reason."""
        functions = dict(build_human=self.human_svc.build_human, load_human=self.human_svc.load_humans)
        try:
            data = dict(await request.json())
            function = functions[data.pop('index')]
        except (ValueError, TypeError, KeyError):
            return web.json_response(dict(error='The request has to be JSON with one of these as index: %s' % ', '.join(functions)), status=400)
        answer = await function(data)
        if answer is None:
            return web.json_response(dict(error='The human was not built. The log of the server says why.'), status=500)
        return web.json_response(answer)
