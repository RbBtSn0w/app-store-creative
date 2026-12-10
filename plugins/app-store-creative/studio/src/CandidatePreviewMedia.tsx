type Props = { candidateId: string; assets: Record<string, unknown> };

interface PreviewGroup {
  scope: string;
  previewPath?: string;
  posterPath?: string;
}

const artifactUrl = (candidateId: string, logicalPath: string) =>
  '/api/artifacts/' +
  encodeURIComponent(candidateId) +
  '/' +
  logicalPath.split('/').map(encodeURIComponent).join('/');

export function CandidatePreviewMedia({ candidateId, assets }: Props) {
  const groups = new Map<string, PreviewGroup>();
  for (const key of Object.keys(assets).sort()) {
    if (!Object.hasOwn(assets, key)) continue;
    if (key === 'preview/app_preview.mp4' || key.endsWith('/preview/app_preview.mp4')) {
      const scope = key === 'preview/app_preview.mp4' ? '' : key.slice(0, -'/preview/app_preview.mp4'.length);
      const entry = groups.get(scope) ?? { scope };
      entry.previewPath = key;
      groups.set(scope, entry);
    } else if (key === 'preview/poster.png' || key.endsWith('/preview/poster.png')) {
      const scope = key === 'preview/poster.png' ? '' : key.slice(0, -'/preview/poster.png'.length);
      const entry = groups.get(scope) ?? { scope };
      entry.posterPath = key;
      groups.set(scope, entry);
    }
  }
  const entries = Array.from(groups.values());
  if (entries.length === 0) return null;

  return <section aria-label="App Preview review" className="my-4 space-y-4">
    <h3 className="font-semibold">App Preview and poster</h3>
    {entries.map(({ scope, previewPath, posterPath }) => {
      const previewUrl = previewPath ? artifactUrl(candidateId, previewPath) : undefined;
      const posterUrl = posterPath ? artifactUrl(candidateId, posterPath) : undefined;
      return (
        <div key={scope || 'default'} className="space-y-3">
          {scope && <p className="text-xs font-mono text-white/60">{scope}</p>}
          {previewUrl && <video aria-label={scope ? `App Preview (${scope})` : 'App Preview'} controls muted playsInline preload="metadata"
            className="w-full rounded-lg" src={previewUrl}
            poster={posterUrl} />}
          {posterUrl && <a href={posterUrl} target="_blank" rel="noreferrer">
            <img className="w-full rounded-lg" src={posterUrl} alt={scope ? `App Preview poster (${scope})` : 'App Preview poster'} />
          </a>}
        </div>
      );
    })}
  </section>;
}
