import { useCallback, useEffect, useRef, useState } from 'react';
import { PreviewCapturePanel } from './PreviewCapturePanel';

type Caption = { kind: 'caption'; id: string; text: string; position: 'top' | 'bottom'; startMs: number; endMs: number };
type Shot = {
  id: string; scene: string; action: string; startState: string; result: string; take: string;
  sourceStartMs: number; sourceEndMs: number; outputStartMs: number; outputEndMs: number;
  resultOutputMs: number; holdMs: number; reuseReason?: string; overlays: { kind: string }[];
  resultRegion: [number, number, number, number];
  actionEvidence?: { method: string; sourceStartMs: number; sourceEndMs: number };
  orientationReview?: { source: string; target: string };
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
  captureId?: string; hasRecipe?: boolean; recipeSha256?: string; recipeError?: string;
  baseDraftId?: string; assemblySeconds?: number;
  direction?: { brief: string; wideFallback: boolean; beats: DirectionBeat[] };
};
type Proposal = {
  id: string; key: string; decision: string; reason: string; baseRevision: string;
  baseDraftId?: string; acceptedDraft?: string;
  impact: { shots: { id: string; beforeMs: [number, number]; afterMs: [number, number] }[]; posterChanged: boolean };
};
type ReviewNote = { id: string; draft: string; shot: string; outputMs: number; outputFrame?: number; text: string };
type Application = { id: string; proposal: string; status: 'applied' | 'restored' | 'conflict'; restoreOf?: string; reason?: string };
type ApplicationPlan = {
  id: string; proposal: string; variant: string; revision: string; previewDigest: string; restoreOf?: string;
  scope: { platform: string; locale: string; target: string };
  beforeVariant: unknown; afterVariant: unknown; takes: Record<string, unknown>;
};
type Review = {
  story: { id: string; benefit: string } | null;
  revision: string; variants: Variant[]; drafts?: Draft[]; proposals?: Proposal[]; notes?: ReviewNote[];
  applications?: Application[];
  repeatedBeats?: string[][];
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

export function outputFrameAt(ms: number, { duration, fps }: Pick<Plan, 'duration' | 'fps'>) {
  return Math.min(Math.round(duration * fps) - 1, Math.max(0, Math.floor(ms * fps / 1000 + 0.000001)));
}

export function frameSeekSeconds(frame: number, fps: number) {
  // Browser seek times can be rounded to microseconds. Seek inside the frame.
  return (frame + 0.5) / fps;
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

export function PreviewWorkspace({ dirty, onConfigChanged }: { dirty: boolean; onConfigChanged: (apply: () => ReturnType<typeof query>) => ReturnType<typeof query> }) {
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
  const [application, setApplication] = useState<ApplicationPlan>();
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
  const canRevise = !!draft?.recipeSha256;

  function seek(ms: number) {
    if (!primary.current || !playingPlan) return;
    const frame = outputFrameAt(ms, playingPlan);
    const at = frame * 1000 / playingPlan.fps;
    primary.current.currentTime = frameSeekSeconds(frame, playingPlan.fps);
    setTime(at);
    alignComparison(at);
  }

  function alignComparison(at: number) {
    if (!playingPlan || !compare || !secondary.current || secondary.current.readyState === 0) return;
    const beat = playingPlan.shots.find(item => item.outputStartMs <= at && at < item.outputEndMs);
    const corresponding = beat && compare.plan.shots.find(item => item.id === beat.id);
    if (beat && corresponding) {
      const frame = outputFrameAt(matchingBeat(beat, corresponding, at), compare.plan);
      const target = frameSeekSeconds(frame, compare.plan.fps);
      if (Math.abs(secondary.current.currentTime - target) >= 0.5 / compare.plan.fps) {
        secondary.current.currentTime = target;
      }
    }
  }

  async function action(payload: Record<string, unknown>, description: string) {
    if (!review || locked) return;
    setMessage(''); setError(''); setWorking(description);
    try {
      const send = () => query(payload, review.revision);
      const changesConfig = payload.action === 'apply' ||
        (payload.action === 'decision' && ['accepted', 'restored'].includes(String(payload.decision)));
      const result = await (changesConfig ? onConfigChanged(send) : send());
      const rendered = payload.action === 'draft' || payload.action === 'capture-draft';
      if (rendered) {
        setVariantKey(result.key); setDraftId(result.id); setTime(0);
      }
      if (payload.action === 'note') setFeedback('');
      if (payload.action === 'apply-plan') setApplication(result);
      if (payload.action === 'apply') {
        setApplication(undefined);
        if (result.status === 'conflict') throw new Error(result.reason || 'The project recipe changed');
      }
      if (payload.action === 'decision' && payload.decision === 'accepted' && result.draft) {
        setDraftId(result.draft);
      }
      if (payload.action === 'decision' && payload.decision === 'restored') {
        setDraftId('');
        setTime(0);
      }
      await refresh();
      setMessage(rendered
        ? (result.cache.video ? 'Draft ready · verified video reused' : 'Draft ready')
        : payload.action === 'note' ? 'Note saved for the Agent'
        : payload.action === 'apply-plan' ? ''
        : payload.action === 'apply' ? (result.status === 'restored' ? 'Project recipe restored' : 'Applied to the project recipe')
        : payload.action === 'decision' && payload.decision === 'accepted' ? 'Draft accepted for Studio review'
        : 'Revision saved');
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setWorking('');
    }
  }

  function propose(edit: Record<string, unknown>, reason: string) {
    if (draft?.recipeSha256) void action({ action: 'propose', variant: draft.key, draft: draft.id,
      recipeSha256: draft.recipeSha256, edit, reason }, 'Checking proposal…');
  }

  function renderDraft(proposal: Proposal | null) {
    if (!variant) return;
    if (proposal) setComparison(proposal.baseDraftId ?? draft?.id ?? '');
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
      <PreviewCapturePanel dirty={locked} onCreateDraft={(spec, shot, artifact, actionMarks) => {
        void action({ action: 'capture-draft', spec, shot, artifact, captions: null, duration: null, actionMarks },
          'Composing the verified capture…');
      }} />
      <div className="flex flex-wrap items-end gap-4 p-4 rounded-xl border border-white/10 bg-white/5">
        <label className="min-w-52 text-xs text-white/70">Language and device
          <select value={variant?.key ?? ''} onChange={event => {
            setVariantKey(event.target.value); setDraftId(''); setApplication(undefined); setTime(0);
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
                onTimeUpdate={event => {
                  const at = event.currentTarget.currentTime * 1000;
                  setTime(at);
                  if (secondary.current?.paused) alignComparison(at);
                }}
                onError={() => setError('Could not play this draft. Refresh or render it again.')} />
              {compare && <video key={compare.id} ref={secondary} src={url(compare.id, 'video')}
                poster={url(compare.id, 'poster')} controls playsInline muted preload="metadata" aria-label="Comparison App Preview draft"
                onLoadedMetadata={() => alignComparison(time)}
                className={'rounded-lg bg-black w-full mx-auto ' + (compact ? 'max-w-80' : 'max-h-[510px]')} />}
            </div>
            {compare && shot && !compare.plan.shots.some(item => item.id === shot.id) &&
              <p className="text-xs text-amber-200">This comparison draft has no matching beat.</p>}
            <label className="block text-sm">Timeline <span className="font-mono text-indigo-200 ml-2">{stamp(time)} / {stamp(plan.duration * 1000)}</span>
              <input className="block w-full" type="range" min={0} max={Math.round(plan.duration * plan.fps) - 1} step={1}
                value={outputFrameAt(time, plan)} onChange={event => seek(Number(event.target.value) * 1000 / plan.fps)} />
            </label>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => { primary.current?.pause(); seek((outputFrameAt(time, plan) - 1) * 1000 / plan.fps); }}>Previous frame</button>
              <button type="button" onClick={() => { primary.current?.pause(); seek((outputFrameAt(time, plan) + 1) * 1000 / plan.fps); }}>Next frame</button>
              <button type="button" disabled={locked || !canRevise} onClick={() => propose({ kind: 'poster',
                outputFrame: outputFrameAt((primary.current?.currentTime ?? time / 1000) * 1000, plan) },
              'Use the reviewed frame for the poster')}>Choose this poster</button>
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
            {draft?.assemblySeconds !== undefined && <p>{draft.assemblySeconds} s frame analysis and assembly</p>}
            {draft?.hasRecipe && <a className="text-indigo-200" href={api + '/' + encodeURIComponent(draft.id) + '/recipe'}
              download="preview-draft-recipe.json">Download editable recipe</a>}
          </div>
          {draft?.recipeError && <p role="status" className="text-xs text-amber-200">Render a new draft to revise this recipe.</p>}
        </div>
        <aside className="rounded-xl border border-white/10 bg-white/5 p-4 space-y-4">
          <h3 className="font-semibold">Shots</h3>
          {!!review.repeatedBeats?.length && <p className="text-xs text-amber-200">Review repeated actions and results in {review.repeatedBeats.map(group => group.join(', ')).join(' · ')}.</p>}
          {draft?.direction && <p className="text-xs text-white/75">{draft.direction.brief}</p>}
          <ol className="space-y-2">
            {plan.shots.map(item => {
              const direction = draft?.direction?.beats.find(beat => beat.step === item.id);
              return <li className={'p-3 rounded-lg border ' + (shot?.id === item.id ? 'border-indigo-400/60 bg-indigo-400/10' : 'border-white/10')} key={item.id}>
              <p className="text-sm">{item.action}</p>
              <p className="text-xs mt-1 text-white/65">{item.startState}</p>
              <p className="text-xs mt-2 text-white/80">{item.result}</p>
              <p className="text-xs mt-1 text-white/60">{item.take}{item.reuseReason ? ' · ' + item.reuseReason : ''}</p>
              {item.actionEvidence && <p className="text-xs mt-1 text-white/65">Action evidence {stamp(item.actionEvidence.sourceStartMs)}–{stamp(item.actionEvidence.sourceEndMs)} in source</p>}
              {item.orientationReview && <p className="text-xs mt-1 text-amber-200">{item.orientationReview.source} take in a {item.orientationReview.target} preview. Review the result in the small player.</p>}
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
            event.preventDefault(); void action({ action: 'note', draft: draft.id,
              outputFrame: outputFrameAt((primary.current?.currentTime ?? time / 1000) * 1000, draft.plan), text: feedback }, 'Saving note…');
          }}>
            <label className="text-xs text-white/75">What should change?
              <textarea rows={2} maxLength={2000} required value={feedback} onChange={event => setFeedback(event.target.value)} />
            </label>
            <button type="submit" disabled={locked || !feedback.trim()}>Save timed note</button>
          </form>
          <ul className="space-y-2">
            {notes.map(item => <li key={item.id} className="text-sm flex items-start gap-2 break-words">
              <button type="button" className="text-xs shrink-0" onClick={() => seek(item.outputFrame === undefined
                ? item.outputMs : item.outputFrame * 1000 / draft.plan.fps)}>{stamp(item.outputMs)} · {item.shot}</button>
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
          const rendered = drafts.find(item => item.id === proposal.acceptedDraft)
            ?? drafts.find(item => item.revisionId === proposal.id);
          const pinned = !!proposal.baseDraftId;
          const applied = pinned && review.applications?.find(item => item.proposal === proposal.id && item.status === 'applied'
            && !review.applications?.some(record => record.restoreOf === item.id && record.status === 'restored'));
          const canAccept = pinned && draft?.revisionId === proposal.id;
          return <li key={proposal.id} className="rounded-lg border border-white/10 p-3 space-y-2">
            <div className="text-sm font-medium">{proposal.reason} <span className="ml-2 text-xs text-white/60">{applied ? 'Applied' : proposal.decision === 'accepted' && pinned ? 'Accepted in Studio' : proposal.decision}</span></div>
            <ul className="text-xs text-white/65 space-y-1">{proposal.impact.shots.map(item => <li key={item.id}>
              {item.id} · {item.beforeMs.map(stamp).join('–')} → {item.afterMs.map(stamp).join('–')}
            </li>)}</ul>
            {proposal.impact.posterChanged && <p className="text-xs text-white/65">Poster frame changes.</p>}
            <div className="flex flex-wrap gap-2">
              {rendered && <button type="button" onClick={() => {
                setComparison(proposal.baseDraftId ?? drafts.find(item => item.matchesSaved && item.id !== rendered.id)?.id
                  ?? (draft?.id !== rendered.id ? draft?.id : '') ?? '');
                setDraftId(rendered.id); setTime(0);
              }}>Review revision</button>}
              {proposal.decision === 'pending' && <>
                <button type="button" disabled={locked || (!pinned && proposal.baseRevision !== review.revision)}
                  onClick={() => renderDraft(proposal)}>Render proposal</button>
                {pinned && <button type="button" className="primary" disabled={locked || !canAccept}
                  onClick={() => { void action({ action: 'decision', decision: 'accepted', proposal: proposal.id, draft: draft?.id }, 'Accepting reviewed draft…'); }}>Accept reviewed draft</button>}
                <button type="button" disabled={locked} onClick={() => { void action({ action: 'decision', decision: 'discarded', proposal: proposal.id }, 'Discarding proposal…'); }}>Discard proposal</button>
              </>}
              {proposal.acceptedDraft && !applied && <button type="button" className="primary" disabled={locked}
                onClick={() => { void action({ action: 'apply-plan', proposal: proposal.id }, 'Checking application scope…'); }}>Review application</button>}
              {applied && pinned && <button type="button" disabled={locked}
                onClick={() => { void action({ action: 'apply-plan', proposal: proposal.id, restoreOf: applied.id }, 'Checking restoration scope…'); }}>Review restoration</button>}
              {proposal.decision === 'accepted' && !pinned && <button type="button" disabled={locked}
                onClick={() => { void action({ action: 'decision', decision: 'restored', proposal: proposal.id }, 'Restoring earlier recipe…'); }}>Restore earlier recipe</button>}
            </div>
          </li>;
        })}</ul>
      </section>}
      {application && <section className="rounded-xl border border-indigo-400/50 bg-indigo-500/10 p-4 space-y-3" aria-label="Review project recipe changes">
        <h3 className="font-semibold">{application.restoreOf ? 'Restore the previous project recipe' : 'Apply the accepted draft to the project'}</h3>
        <p className="text-sm">{application.scope.platform} · {application.scope.locale} · {application.scope.target}</p>
        <details className="text-sm">
          <summary className="cursor-pointer">Inspect the recipe changes</summary>
          <pre className="mt-2 max-h-56 overflow-auto text-xs">{JSON.stringify({
            before: application.beforeVariant, after: application.afterVariant, takes: application.takes,
          }, null, 2)}</pre>
        </details>
        {application.revision !== review.revision && <p role="alert" className="text-sm text-amber-200">Project changed. Review the current scope again.</p>}
        <div className="flex flex-wrap gap-2">
          <button type="button" className="primary" disabled={locked || application.revision !== review.revision}
            onClick={() => { void action({ action: 'apply', proposal: application.proposal, operation: application.id,
              previewDigest: application.previewDigest, restoreOf: application.restoreOf }, 'Saving the reviewed project recipe…'); }}>
            {application.restoreOf ? 'Restore project recipe' : 'Apply to project'}
          </button>
          <button type="button" disabled={!!working} onClick={() => setApplication(undefined)}>Cancel</button>
        </div>
      </section>}
    </div>}
  </section>;
}
