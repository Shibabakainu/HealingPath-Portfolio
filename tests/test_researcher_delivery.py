"""No private original can enter the static export, even if it has an image suffix."""
from pathlib import Path
import pytest
from scripts.build_public import public_name,build,PUBLIC,ROOT
from scripts.serve_frontend import approved_research_image
from healingpath.deployment import create_app
from fastapi.testclient import TestClient

@pytest.mark.parametrize('name',[
 'assets/researcher_photos/originals/kappa_bridge.jpg',
 'assets/spots/resercher_photos/originals/kappa_bridge.jpg',
 'assets/spots/resercher_photos/ORIGINALS/kappa_bridge.jpg',
 'assets/researcher_photos/public/unreviewed.jpg',
 'assets/spots/resercher_photos/public/kappa_bridge.jpg',
 'assets/researcher_photos/public/../originals/kappa_bridge.jpg',
])
def test_original_and_unreviewed_paths_denied(name):
 assert not public_name(name)

def test_only_three_named_delivery_copies_allowed():
 for name in ('kappa_bridge','kamikochi_swing','mountain_sunset'):
  assert public_name('assets/researcher_photos/public/'+name+'.webp')
 assert not approved_research_image('assets/researcher_photos/public/unreviewed.webp')

def test_real_public_export_excludes_originals(tmp_path):
 import shutil
 for name in PUBLIC:
  target=tmp_path/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
 for name in ('assets/spots/resercher_photos/originals/kappa_bridge.jpg','assets/researcher_photos/originals/kappa_bridge.jpg','assets/researcher_photos/public/unreviewed.webp','assets/researcher_photos/public/kappa_bridge.webp'):
  p=tmp_path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'synthetic image probe')
 exported=build(tmp_path)
 assert sorted(p.relative_to(exported).as_posix() for p in exported.rglob('*.webp'))==['assets/researcher_photos/public/kappa_bridge.webp']
 with TestClient(create_app(exported)) as c:
  assert c.get('/assets/researcher_photos/public/kappa_bridge.webp').status_code==200
  for name in ('/assets/spots/resercher_photos/originals/kappa_bridge.jpg','/assets/researcher_photos/originals/kappa_bridge.jpg','/assets/researcher_photos/public/unreviewed.webp'):
   assert c.get(name).status_code==404
