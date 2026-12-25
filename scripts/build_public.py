"""Export only the existing frontend allowlist and approved image types."""
from pathlib import Path
import shutil
from scripts.serve_frontend import PUBLIC, ROOT, approved_research_image

IMAGE_TYPES = {'.png', '.jpg', '.jpeg', '.webp', '.svg'}


def public_name(name):
    parts = name.split('/')
    if not name or '\\' in name or '%' in name or any(p in ('.', '..') or p.lower()=='originals' for p in parts):
        return False
    return name in PUBLIC or (name.startswith('assets/') and approved_research_image(name) and
        not any(p.startswith('.') for p in parts) and Path(name).suffix.lower() in IMAGE_TYPES)


def build(root=ROOT):
    root = Path(root).resolve()
    folder = root/'build'
    destination = folder/'public'
    # A fixed, checked disposable build target; never accept a deletion path from CLI.
    if folder.is_symlink() or destination.is_symlink():
        raise ValueError('Build target must not be a symlink')
    if destination.resolve() != root/'build'/'public':
        raise ValueError('Unexpected build target')
    sources = [(root/name, name) for name in sorted(PUBLIC)]
    if (root/'assets').is_dir():
        sources += [(p, p.relative_to(root).as_posix()) for p in sorted((root/'assets').rglob('*'))
                    if p.is_file() and public_name(p.relative_to(root).as_posix())]
    for source, name in sources:
        resolved = source.resolve()
        if not source.is_file() or not resolved.is_relative_to(root):
            raise ValueError('Public asset missing or escapes project')
        if name.startswith('assets/') and not resolved.is_relative_to((root/'assets').resolve()):
            raise ValueError('Image escapes assets')
        if source.is_symlink() or any(p.is_symlink() for p in source.parents if p != root):
            raise ValueError('Symlinked public assets are not exported')
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    for source, name in sources:
        target = destination/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return destination


if __name__ == '__main__':
    result = build()
    print('Approved frontend export built; no repository/runtime files included.')
