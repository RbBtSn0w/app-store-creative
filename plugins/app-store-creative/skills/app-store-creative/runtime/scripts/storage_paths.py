"""Storage root resolution and workspace paths independent of lifecycle operations."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import sys


def overlaps(a, b):
    return a == b or a.is_relative_to(b) or b.is_relative_to(a)


STORAGE_DEFAULTS = {'workspaceRoot': '.creative', 'objectRoot': '.creative/objects',
                    'releaseRoot': 'creative-releases', 'publicationRoot': 'creative-publications'}
CONSOLIDATED_CONFIG_RELPATH = '.creative/config.json'
LEGACY_CONFIG_RELPATH = 'creative.config.json'


def external_state_root(project_root) -> Path:
    """Resolve an isolated per-worktree external runtime state root outside the repository."""
    repo_root = Path(project_root).resolve()
    repo_hash = hashlib.sha256(str(repo_root).encode('utf-8')).hexdigest()[:16]
    override = os.environ.get('CREATIVE_STATE_DIR', '').strip()
    if override:
        raw_base = Path(override).expanduser()
        if not raw_base.is_absolute():
            raise ValueError('CREATIVE_STATE_DIR must be an explicit absolute path')
        base = raw_base.resolve()
    elif sys.platform == 'darwin':
        base = (Path.home() / 'Library' / 'Caches' / 'app-store-creative').resolve()
    else:
        base = (Path.home() / '.cache' / 'app-store-creative').resolve()
    candidate = base / repo_hash
    if base.is_relative_to(repo_root) or overlaps(candidate, repo_root):
        raise ValueError('External state root must be outside the repository checkout')
    return candidate


def effective_storage_defaults(project_root, *, consolidated_layout: bool = False) -> dict[str, str]:
    if not consolidated_layout:
        return dict(STORAGE_DEFAULTS)
    ws = str(external_state_root(project_root))
    return {
        'workspaceRoot': ws,
        'objectRoot': str(Path(ws) / 'objects'),
        'releaseRoot': '.creative/releases',
        'publicationRoot': '.creative/publications',
    }


@dataclass(frozen=True)
class StoragePaths:
    project: Path
    workspace: Path
    objects: Path
    releases: Path
    publications: Path

    @classmethod
    def resolve(cls, root, config, *, consolidated_layout: bool = False):
        root = Path(root).resolve()
        raw = config.get('storage', {})
        if not isinstance(raw, dict):
            raise ValueError('storage must be an object')
        defaults = effective_storage_defaults(root, consolidated_layout=consolidated_layout)
        unknown = set(raw) - set(defaults)
        if unknown:
            raise ValueError(f'Unknown storage fields: {sorted(unknown)}')
        paths = []
        for key, default in defaults.items():
            if key == 'objectRoot':
                ws_default = raw.get('workspaceRoot', defaults['workspaceRoot'])
                value = raw.get(key, str(Path(ws_default) / 'objects'))
            else:
                value = raw.get(key, default)
            if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
                raise ValueError(f'Invalid storage path: {key}')
            path = Path(value)
            resolved = (path if path.is_absolute() else root / path).resolve()
            if not path.is_absolute() and not resolved.is_relative_to(root):
                raise ValueError('External storage requires an explicit absolute path, not a relative escape')
            if resolved == root:
                raise ValueError('Storage cannot be the project root')
            if resolved == Path(resolved.anchor) or overlaps(resolved, root / '.git'):
                raise ValueError('Storage cannot contain repository metadata or filesystem root')
            paths.append(resolved)
        workspace, objects, releases, publications = paths
        if workspace == objects or (overlaps(workspace, objects) and not objects.is_relative_to(workspace)):
            raise ValueError('Storage overlap: workspace cannot be inside object root')
        for a, b in ((releases, publications), (releases, workspace), (releases, objects),
                     (publications, workspace), (publications, objects)):
            if overlaps(a, b):
                raise ValueError('Storage roots overlap')
        return cls(root, workspace, objects, releases, publications)

    def binding(self):
        return {key: str(getattr(self, key)) for key in ('workspace', 'objects', 'releases', 'publications')}

    @property
    def inputs(self) -> Path:
        return self.workspace / 'inputs'

    @property
    def pipeline(self) -> Path:
        return self.workspace / 'pipeline'

    @property
    def dist(self) -> Path:
        return self.workspace / 'dist'

    @property
    def cache(self) -> Path:
        return self.workspace / '.cache'

    @staticmethod
    def ensure_cache_isolation(cache_path: Path) -> Path:
        p = Path(cache_path)
        if p.is_symlink():
            raise ValueError('Symlinked cache directory')
        p.mkdir(parents=True, exist_ok=True)
        if p.is_symlink():
            raise ValueError('Symlinked cache directory')
        gitignore = p / '.gitignore'
        if gitignore.is_symlink():
            raise ValueError('Symlinked cache ignore file')
        if not gitignore.exists() or gitignore.read_text() != '*\n':
            gitignore.write_text('*\n')
        return p

    def ensure_layers(self) -> dict[str, Path]:
        """Ensure the RFC #46 4-layer workspace layout exists."""
        layers = {
            'inputs': self.inputs,
            'pipeline': self.pipeline,
            'dist': self.dist,
            'cache': self.cache,
        }
        for name, path in layers.items():
            path.mkdir(parents=True, exist_ok=True)
        self.ensure_cache_isolation(layers['cache'])
        return layers

    def layer_paths(self) -> dict[str, Path]:
        return {
            'inputs': self.workspace / 'inputs',
            'pipeline': self.workspace / 'pipeline',
            'dist': self.workspace / 'dist',
            'cache': self.workspace / '.cache',
        }

    def resolve_layer(self, name: str) -> Path:
        valid_layers = {'inputs', 'pipeline', 'dist', 'cache'}
        if name not in valid_layers:
            raise ValueError(f"Unknown workspace layer: {name}. Expected one of {sorted(valid_layers)}")
        if name == 'cache':
            return self.cache
        return getattr(self, name)
