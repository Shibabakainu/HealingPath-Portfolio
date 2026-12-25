"""Same-origin deployment adapter; business API and research policies are untouched."""
from starlette.responses import PlainTextResponse, RedirectResponse
from starlette.staticfiles import StaticFiles
from .api import app as api
from scripts.build_public import public_name
from scripts.serve_frontend import ROOT
from .proxy import TrustedIngress


def create_app(public_directory):
    static = StaticFiles(directory=public_directory, check_dir=False, follow_symlink=False)

    async def application(scope, receive, send):
        if scope['type'] != 'http':
            return await api(scope, receive, send)
        path = scope['path']
        if path == '/api' or path.startswith('/api/'):
            return await api(scope, receive, send)
        if path == '/':
            return await RedirectResponse('/index.html')(scope, receive, send)
        if scope['method'] not in ('GET', 'HEAD') or not public_name(path.lstrip('/')):
            return await PlainTextResponse('Not found', status_code=404)(scope, receive, send)
        # StaticFiles requires an exception handler when used outside a Starlette router.
        from starlette.exceptions import HTTPException
        try:
            return await static(scope, receive, send)
        except HTTPException as error:
            return await PlainTextResponse('Not found', status_code=error.status_code)(scope, receive, send)
    return TrustedIngress(application)


app = create_app(ROOT/'build'/'public')
