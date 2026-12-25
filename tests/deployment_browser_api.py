"""Local-only packaged same-origin harness. Never deploy this test application."""
import os
os.environ['HEALINGPATH_TRUSTED_ORIGINS']='http://127.0.0.1:8002'
from auth_browser_api import app as isolated_api  # Installs fake providers and temporary DB.
from healingpath.deployment import create_app
from scripts.serve_frontend import ROOT

# create_app dispatches to the same production API object overridden by the harness.
app = create_app(ROOT/'build'/'public')
