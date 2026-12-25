"""Restricted static server: never serve the repository root with http.server."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote,urlsplit

ROOT=Path(__file__).resolve().parent.parent
PUBLIC={'maps-ui.js','navigation-state.js','product-ui.css','site-ui.js','origin-ui.js','engagement-guidance.js','engagement-ui.js','researcher-photos.js','index.html','homepage.js','spot-gallery.js','HealingPath_Prototype.html','login.html','register.html','styles.css','journey.js','activity.js','auth-client.js','auth-pages.js','profile-state.js','experience-state.js','feedback.js','personalization-ui.js','explanation.js','spot-images.js','localization.js','localization-messages.js','spot-display.js','data/journey_metadata.json','data/activity_metadata.json'}
PUBLIC.add('directions.js')
PUBLIC.add('access-map.js')
RESEARCHER_IMAGES={'assets/researcher_photos/public/'+name+'.webp' for name in ('kappa_bridge','kamikochi_swing','mountain_sunset')}

def approved_research_image(name):
    return not any(p.lower() in ('researcher_photos','resercher_photos') for p in Path(name).parts) or name in RESEARCHER_IMAGES

class PublicHandler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT),**kwargs)
    def send_head(self):
        raw=unquote(urlsplit(self.path).path)
        # Reject ambiguous encodings/separators and dot segments before resolving.
        if '\\' in raw or '%' in raw or any(p in ('.','..') or p.lower()=='originals' for p in raw.split('/')):
            return self.send_error(404)
        name=raw.lstrip('/')
        if not name:name='index.html';self.path='/'+name
        resolved=(ROOT/name).resolve()
        allowed=name in PUBLIC or (name.startswith('assets/') and resolved.is_relative_to((ROOT/'assets').resolve()) and resolved.suffix.lower() in {'.png','.jpg','.jpeg','.webp','.svg'} and not any(p.startswith('.') for p in Path(name).parts))
        if not allowed or not approved_research_image(name) or not resolved.is_relative_to(ROOT) or not resolved.is_file():return self.send_error(404)
        return super().send_head()

if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',5500),PublicHandler).serve_forever()
