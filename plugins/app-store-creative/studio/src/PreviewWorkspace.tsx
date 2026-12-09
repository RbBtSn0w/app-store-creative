import { useCallback, useEffect, useRef, useState } from 'react';
import { PreviewCapturePanel } from './PreviewCapturePanel';

type Caption = { kind: 'caption'; id: string; text: string; position: 'top' | 'bottom'; startMs: number; endMs: number };
type Shot = {
  id: string; scene: string; action: string; startState: string; result: string; take: string;
  sourceStartMs: number; sourceEndMs: number; outputStartMs: number; outputEndMs: number;
  resultOutputMs: number; holdMs: number; reuseReason?: string; overlays: { kind: string }[];
  resultRegion: [number, number, number, number];
};
type Plan = { story: string; width: number; height: number; duration: number; fps: number; posterSeconds: number; shots: Shot[] };
type Variant = { key: string; locale: string; target: string; plan?: Plan; error?: string };
type SourceChange = { fromSourceMs: number; throughSourceMs: number };
type DirectionBeat = { step: string; moves?: { startMs: number; endMs: number; zoom: number }[];
  observedChange: SourceChange | null; sceneChange?: SourceChange; detailChange?: SourceChange;
  highlights: { region: number[] }[] };
type Draft = {
  id: string; key: string; plan: Plan; revisionId?: string; baseRevision: string;
  matchesSaved: boolean;
  elapsedSeconds: number; cache: { video: boolean; poster: boolean };
  captureId?: string; hasRecipe?: boolean;
  direction?: { brief: string; wideFallback: boolean; beats: DirectionBeat[] };
};
type Proposal = {
  id: string; key: string; decision: string; reason: string; baseRevision: string;
  impact: { shots: { id: string; beforeMs: [number, number]; afterMs: [number, number] }[]; posterChanged: boolean };
};
type ReviewNote = { id: string; draft: string; shot: string; outputMs: number; text: string };
type Review = {
  story: { id: string; benefit: string } | null;
  revision: string; variants: Variant[]; drafts?: Draft[]; proposals?: Proposal[]; notes?: ReviewNote[];
  sharedTakes?: { sha256: string; variants: string[] }[];
};

const api = '/api/preview-story';
const url = (draft: string, kind: 'video' | 'poster' | 'frames') => api + '/' + encodeURIComponent(draft) + '/' + kind;
const stamp = (ms: number) => {
  const seconds = Math.floor(ms / 1000);
  return String(Math.floor(seconds / 60)).padStart(2, '0') + ':' + String(seconds % 60).padStart(2, '0')
    + '.' + String(Math.floor(ms % 1000 / 10)).padStart(2, '0');
};

type BeatTimes = Pick<Shot, 'outputStartMs' | 'resultOutputMs' | 'outputEndMs'>;

export function matchingBeat(source: BeatTimes, destination: BeatTimes, time: number) {
  const [start, end, correspondingStart, correspondingEnd] = time < source.resultOutputMs
    ? [source.outputStartMs, source.resultOutputMs, destination.outputStartMs, destination.resultOutputMs]
    : [source.resultOutputMs, source.outputEndMs, destination.resultOutputMs, destination.outputEndMs];
  const proportion = Math.max(0, Math.min(1, (time - start) / Math.max(1, end - start)));
  return correspondingStart + proportion * (correspondingEnd - correspondingStart);
}

async function query(payload?: unknown, revision?: string) {
  const response = await fetch(api, payload === undefined ? { cache: 'no-store' } : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'If-Match': '"' + revision + '"' },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'App Preview request failed');
  return result;
}

export function PreviewWorkspace({ dirty, onConfigChanged }: { dirty: boolean; onConfigChanged: () => Promise<void> }) {
  const [review, setReview] = useState<Review>();
  const [variantKey, setVariantKey] = useState('');
  const [draftId, setDraftId] = useState('');
  const [comparison, setComparison] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [working, setWorking] = useState('');
  const [time, setTime] = useState(0);
  const [compact, setCompact] = useState(false);
  const [feedback, setFeedback] = useState('');
  const primary = useRef<HTMLVideoElement>(null);
  const secondary = useRef<HTMLVideoElement>(null);
  const refresh = useCallback(async () => {
    const next: Review = await query();
    setReview(next);
    return next;
  }, []);
  useEffect(() => { void refresh().catch(reason => setError(reason.message)); }, [refresh]);

  const variant = review?.variants.find(item => item.key === variantKey) ?? review?.variants[0];
  const drafts = review?.drafts?.filter(draft => draft.key === variant?.key) ?? [];
  const draft = drafts.find(item => item.id === draftId) ?? drafts.find(item => item.matchesSaved) ?? drafts[0];
  const compare = review?.drafts?.find(item => item.id === comparison && item.id !== draft?.id);
  const plan = draft?.plan ?? variant?.plan;
  const shot = plan?.shots.find(item => item.outputStartMs <= time && time < item.outputEndMs) ?? plan?.shots[0];
  const captions = shot?.overlays.filter((item): item is Caption => item.kind === 'caption') ?? [];
  const proposals = review?.proposals?.filter(item => item.key === variant?.key) ?? [];
  const notes = review?.notes?.filter(item => item.draft === draft?.id) ?? [];
  const locked = dirty || !!working;
  const playingPlan = draft?.plan;
  const canRevise = !!variant?.plan && !draft?.captureId;

  function seek(ms: number) {
    if (!primary.current || !playingPlan) return;
    const end = playingPlan.duration * 1000 - 1000 / playingPlan.fps;
    const at = Math.max(0, Math.min(end, ms));
    primary.current.currentTime = at / 1000;
    setTime(at);
    const beat = playingPlan.shots.find(item => item.outputStartMs <= at && at < item.outputEndMs);
    const corresponding = beat && compare?.plan.shots.find(item => item.id === beat.id);
    if (secondary.current && beat && corresponding) {
      secondary.current.currentTime = Math.min(compare!.plan.duration - 1 / compare!.plan.fps,
        matchingBeat(beat, corresponding, at) / 1000);
    }
  }

  async function action(payload: Record<string, unknown>, description: string) {
    if (!review || locked) return;
    setMessage(''); setError(''); setWorking(description);
    try {
      const result = await query(payload, review.revision);
      const rendered = payload.action === 'draft' || payload.action === 'capture-draft';
      if (rendered) {
        setVariantKey(result.key); setDraftId(result.id); setTime(0);
      }
      if (payload.action === 'note') setFeedback('');
      if (payload.action === 'decision' && payload.decision !== 'discarded') {
        await onConfigChanged();
        setDraftId('');
        setTime(0);
      }
      await refresh();
      setMessage(rendered
        ? (result.cache.video ? 'Draft ready · verified video reused' : 'Draft ready')
        : payload.action === 'note' ? 'Note saved for the Agent' : 'Revision saved');
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setWorking('');
    }
  }

  function propose(edit: Record<string, unknown>, reason: string) {
    if (variant) void action({ action: 'propose', variant: variant.key, edit, reason }, 'Checking proposal…');
  }

  function renderDraft(proposal: Proposal | null) {
    if (!variant) return;
    if (proposal && draft) setComparison(draft.id);
    void action({ action: 'draft', variant: variant.key, proposal: proposal?.id ?? null }, 'Rendering draft…');
  }

  return <section aria-label="App Preview workspace" className="max-w-7xl mx-auto px-6 py-6 space-y-5">
    <header className="flex flex-wrap justify-between gap-4 items-start">
      <div>
        <h2 className="text-xl font-semibold">App Previews</h2>
        {review?.story && <p className="mt-1 text-sm text-white/65">{review.story.benefit}</p>}
      </div>
      <button type="button" disabled={!!working} onClick={() => {
        setError(''); void refresh().catch(reason => setError(reason.message));
      }}>Refresh</button>
    </header>
    {error && <p role="alert" className="rounded-lg border border-red-400/30 bg-red-950/40 p-3 text-sm">{error}</p>}
    {(working || message) && <p role="status" className="text-indigo-200 text-sm">{working || message}</p>}
    {!review && !error && <p role="status">Loading story…</p>}
    {review && !review.story && <div className="rounded-xl border border-white/10 bg-white/5 p-6">
      <h3 className="font-semibold">Start from a real recording</h3>
      <p className="text-sm text-white/65 mt-2">Ask the Agent to plan a story and bind the moments that show each result, then save the project here.</p>
    </div>}
    {review?.story && <div className="space-y-5" aria-busy={!!working}>
      {dirty && <p role="status" className="text-amber-200 text-sm">Save screenshot edits before updating the video story.</p>}
      <PreviewCapturePanel dirty={locked} onCreateDraft={(spec, shot, artifact) => {
        void action({ action: 'capture-draft', spec, shot, artifact, captions: null, duration: null },
          'Composing the verified capture…');
      }} />
      <div className="flex flex-wrap items-end gap-4 p-4 rounded-xl border border-white/10 bg-white/5">
        <label className="min-w-52 text-xs text-white/70">Language and device
          <select value={variant?.key ?? ''} onChange={event => {
            setVariantKey(event.target.value); setDraftId(''); setTime(0);
          }}>
            {!variant && <option value="">No declared variants</option>}
            {review.variants.map(item => <option key={item.key}>{item.key}</option>)}
          </select>
        </label>
        <label className="min-w-36 text-xs text-white/70">Draft
          <select value={draft?.id ?? ''} disabled={!drafts.length} onChange={event => { setDraftId(event.target.value); setTime(0); }}>
            {!drafts.length && <option value="">No draft yet</option>}
            {drafts.map((item, index) => <option key={item.id} value={item.id}>
              {item.revisionId ? 'Revision' : 'Draft'} {drafts.length - index}
              {item.captureId ? ' · From capture' : item.matchesSaved ? ' · Saved recipe' : ''}
            </option>)}
          </select>
        </label>
        <button type="button" className="primary" disabled={locked || !variant?.plan} onClick={() => renderDraft(null)}>Render draft</button>
      </div>
      {variant?.error && !plan && <p role="alert" className="text-sm text-amber-200">{variant.error}</p>}
      {!variant && <p className="text-sm text-amber-200">Enable a target under previewVideo and bind its language and device.</p>}
      {plan && <div className="grid xl:grid-cols-[minmax(0,1fr)_minmax(255px,0.46fr)] gap-5">
        <div className="min-w-0 rounded-xl border border-white/10 bg-[#0F121C] p-4 space-y-4">
          {draft ? <>
            <div className="flex flex-wrap items-end gap-3 justify-between">
              <label className="min-w-48 text-xs text-white/70">Compare at the same story beat
                <select value={compare?.id ?? ''} onChange={event => setComparison(event.target.value)}>
                  <option value="">Single draft</option>
                  {review.drafts?.filter(item => item.id !== draft.id).map(item =>
                    <option key={item.id} value={item.id}>{item.key} · {item.revisionId ? 'Revision' : 'Draft'} · {item.id.slice(0, 6)}</option>
                  )}
                </select>
              </label>
              <button type="button" aria-pressed={compact} onClick={() => setCompact(value => !value)}>Small player</button>
            </div>
            <div className={'grid gap-3 ' + (compare ? 'lg:grid-cols-2' : '')}>
              <video key={draft.id} ref={primary} src={url(draft.id, 'video')}
                poster={url(draft.id, 'poster')} controls playsInline muted preload="metadata" aria-label="Current App Preview draft"
                className={'rounded-lg bg-black w-full mx-auto ' + (compact ? 'max-w-80' : 'max-h-[510px]')}
                onTimeUpdate={event => setTime(event.currentTarget.currentTime * 1000)}
                onError={() => setError('Could not play this draft. Refresh or render it again.')} />
              {compare && <video key={compare.id} ref={secondary} src={url(compare.id, 'video')}
                poster={url(compare.id, 'poster')} controls playsInline muted preload="metadata" aria-label="Comparison App Preview draft"
                className={'rounded-lg bg-black w-full mx-auto ' + (compact ? 'max-w-80' : 'max-h-[510px]')} />}
            </div>
            <label className="block text-sm">Timeline <span className="font-mono text-indigo-200 ml-2">{stamp(time)} / {stamp(plan.duration * 1000)}</span>
              <input className="block w-full" type="range" min={0} max={plan.duration * 1000} step={1000 / plan.fps}
                value={Math.min(time, plan.duration * 1000)} onChange={event => seek(Number(event.target.value))} />
            </label>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => { primary.current?.pause(); seek((Math.round(time * plan.fps / 1000) - 1) * 1000 / plan.fps); }}>Previous frame</button>
              <button type="button" onClick={() => { primary.current?.pause(); seek((Math.round(time * plan.fps / 1000) + 1) * 1000 / plan.fps); }}>Next frame</button>
              <button type="button" disabled={locked} onClick={() => propose({ kind: 'poster', outputMs: Math.floor(time) }, 'Use the reviewed frame for the poster')}>Choose this poster</button>
            </div>
            <details className="text-sm">
              <summary className="cursor-pointer">Poster and representative frames</summary>
              <div className="grid sm:grid-cols-[1fr_1.5fr] items-start gap-4 pt-3">
                <img src={url(draft.id, 'poster')} alt={'Poster at ' + stamp(plan.posterSeconds * 1000)} className="rounded-lg" />
                <img src={url(draft.id, 'frames')} alt="Six frames sampled from the final draft" className="rounded-lg" />
              </div>
            </details>
          </> : <p className="text-sm text-white/65">Render this variant to review the actual composition and poster.</p>}
          <div className="flex flex-wrap justify-between gap-3 text-xs text-white/60">
            <p>{plan.width} × {plan.height} · {plan.fps} fps{draft ? ' · ' + draft.elapsedSeconds + ' s production' : ''}</p>
            {draft?.hasRecipe && <a className="text-indigo-200" href={api + '/' + encodeURIComponent(draft.id) + '/recipe'}
              download="preview-draft-recipe.json">Download editable recipe</a>}
          </div>
        </div>
        <aside className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-4">
          <h3 className="font-semibold">Shots</h3>
          {draft?.direction && <p className="text-xs text-white/75">{draft.direction.brief}</p>}
          <ol className="space-y-2">
            {plan.shots.map(item => {
              const direction = draft?.direction?.beats.find(beat => beat.step === item.id);
              return <li className={'p-3 rounded-lg border ' + (shot?.id === item.id ? 'border-indigo-400/60 bg-indigo-400/10' : 'border-white/10')} key={item.id}>
              <p className="text-sm">{item.action}</p>
              <p className="text-xs mt-1 text-white/65">{item.startState}</p>
              <p className="text-xs mt-2 text-white/80">{item.result}</p>
              <p className="text-xs mt-1 text-white/60">{item.take}{item.reuseReason ? ' · ' + item.reuseReason : ''}</p>
              {item.resultRegion[3] * 320 / plan.width < 9 && <p className="text-xs mt-1 text-amber-200">Inspect the result in the small player.</p>}
              {direction && <details className="mt-2 text-xs text-white/80">
                <summary className="cursor-pointer">Frame evidence and direction</summary>
                <div className="mt-1">{direction.moves?.length ? direction.moves.map(move =>
                  <p key={move.startMs}>Camera moves {stamp(move.startMs)}–{stamp(move.endMs)} to {move.zoom}×</p>)
                  : <p>{draft?.direction?.wideFallback ? 'Wide view protects the result' : 'Camera holds the current view'}</p>}</div>
                {direction.sceneChange && <p>Source window transition {stamp(direction.sceneChange.fromSourceMs)}–{stamp(direction.sceneChange.throughSourceMs)}</p>}
                {direction.observedChange && <p>Source UI change {stamp(direction.observedChange.fromSourceMs)}–{stamp(direction.observedChange.throughSourceMs)}</p>}
                {direction.detailChange && <p>Source detail change {stamp(direction.detailChange.fromSourceMs)}–{stamp(direction.detailChange.throughSourceMs)}</p>}
                <p>{direction.highlights.length} result {direction.highlights.length === 1 ? 'mark' : 'marks'} · {item.holdMs / 1000}s minimum hold</p>
              </details>}
              {draft && <div className="flex flex-wrap gap-2 mt-3">
                <button type="button" className="text-xs" onClick={() => seek(item.outputStartMs)}>Shot {stamp(item.outputStartMs)}</button>
                <button type="button" className="text-xs" onClick={() => seek(item.resultOutputMs + 1000 / plan.fps)}>Result {stamp(item.resultOutputMs)}</button>
              </div>}
            </li>;
            })}
          </ol>
        </aside>
      </div>}
      {draft && <div className={'grid gap-5' + (canRevise ? ' lg:grid-cols-2' : '')}>
        <section className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-3" aria-label="Time-coded notes">
          <h3 className="font-semibold">Notes at {stamp(time)}</h3>
          <form onSubmit={event => {
            event.preventDefault(); void action({ action: 'note', draft: draft.id, outputMs: Math.min(Math.floor(time), draft.plan.duration * 1000 - 1), text: feedback }, 'Saving note…');
          }}>
            <label className="text-xs text-white/75">What should change?
              <textarea rows={2} maxLength={2000} required value={feedback} onChange={event => setFeedback(event.target.value)} />
            </label>
            <button type="submit" disabled={locked || !feedback.trim()}>Save timed note</button>
          </form>
          <ul className="space-y-2">
            {notes.map(item => <li key={item.id} className="text-sm flex items-start gap-2 break-words">
              <button type="button" className="text-xs shrink-0" onClick={() => seek(item.outputMs)}>{stamp(item.outputMs)} · {item.shot}</button>
              <span>{item.text}</span>
            </li>)}
          </ul>
        </section>
        {canRevise && <section className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-3" aria-label="Scoped revisions">
          <h3 className="font-semibold">Revise {variant?.key}</h3>
          {captions.map(caption => <form key={draft.id + ':' + caption.id} className="space-y-2" onSubmit={event => {
            event.preventDefault();
            const values = new FormData(event.currentTarget);
            propose({ kind: 'caption', shot: shot?.id, caption: caption.id, text: values.get('copy'), position: values.get('position') }, 'Adjust the reviewed caption');
          }}>
            <label className="text-xs text-white/75">Caption
              <textarea name="copy" defaultValue={caption.text} rows={2} maxLength={220} required />
            </label>
            <div className="flex items-end gap-2">
              <label className="text-xs text-white/75">Position
                <select name="position" defaultValue={caption.position}><option value="top">Top</option><option value="bottom">Bottom</option></select>
              </label>
              <button type="button" onClick={() => seek(caption.startMs)}>Locate caption</button>
              <button type="submit" disabled={locked}>Propose caption edit</button>
            </div>
          </form>)}
          {shot && <form key={draft.id + ':' + shot.id} className="flex items-end gap-2" onSubmit={event => {
            event.preventDefault();
            propose({ kind: 'hold', shot: shot.id, holdMs: Math.round(Number(new FormData(event.currentTarget).get('hold')) * 1000) }, 'Adjust the minimum result hold');
          }}>
            <label className="text-xs text-white/75">Minimum result hold (s)
              <input name="hold" type="number" min={0.5} max={30} step={0.1} required defaultValue={shot.holdMs / 1000} />
            </label>
            <button type="submit" disabled={locked}>Propose hold</button>
          </form>}
        </section>}
      </div>}
      {!!proposals.length && <section className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-3" aria-label="Revision history">
        <h3 className="font-semibold">Revisions</h3>
        <ul className="space-y-3">{proposals.map(proposal => {
          const rendered = drafts.find(item => item.revisionId === proposal.id);
          return <li key={proposal.id} className="rounded-lg border border-white/10 p-3 space-y-2">
            <div className="text-sm font-medium">{proposal.reason} <span className="ml-2 text-xs text-white/60">{proposal.decision}</span></div>
            <ul className="text-xs text-white/65 space-y-1">{proposal.impact.shots.map(item => <li key={item.id}>
              {item.id} · {item.beforeMs.map(stamp).join('–')} → {item.afterMs.map(stamp).join('–')}
            </li>)}</ul>
            {proposal.impact.posterChanged && <p className="text-xs text-white/65">Poster frame changes.</p>}
            <div className="flex flex-wrap gap-2">
              {rendered && <button type="button" onClick={() => {
                setComparison(drafts.find(item => item.matchesSaved && item.id !== rendered.id)?.id
                  ?? (draft?.id !== rendered.id ? draft?.id : '') ?? '');
                setDraftId(rendered.id); setTime(0);
              }}>Review revision</button>}
              {proposal.decision === 'pending' && <>
                <button type="button" disabled={locked || proposal.baseRevision !== review.revision}
                  onClick={() => renderDraft(proposal)}>Render proposal</button>
                <button type="button" className="primary" disabled={locked || !rendered || proposal.baseRevision !== review.revision}
                  onClick={() => { void action({ action: 'decision', decision: 'accepted', proposal: proposal.id }, 'Accepting revision…'); }}>Accept revision</button>
                <button type="button" disabled={locked} onClick={() => { void action({ action: 'decision', decision: 'discarded', proposal: proposal.id }, 'Discarding proposal…'); }}>Discard proposal</button>
              </>}
              {proposal.decision === 'accepted' && <button type="button" disabled={locked}
                onClick={() => { void action({ action: 'decision', decision: 'restored', proposal: proposal.id }, 'Restoring earlier recipe…'); }}>Restore earlier recipe</button>}
            </div>
          </li>;
        })}</ul>
      </section>}
    </div>}
  </section>;
}
