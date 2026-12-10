import { useEffect, useRef, useState } from 'react';

type Step = { id: string; action: string; visibleResult: string; holdMs: number; frameCues?: unknown[] };
type FrameCheck = { step: string; displayUnixMs: number; observedUnixMs: number };
type EditPlan = { durationMs: number; continuous?: boolean; strategy?: 'evidence'; brief?: string;
  shots?: { step: string; durationMs: number; leadMs: number; coverage: string }[] };
type Task = {
  shot: string; fixture: string; ready: string; holdMs: number;
  intent: { startState: string; action: string; result: string };
  status: 'capture' | 'reuse' | 'review-existing'; reason?: string; steps?: Step[]; editPlan?: EditPlan;
};
type Plan = {
  planId: string; variant: string; tasks: Task[];
  application: { bundleId: string; width: number; height: number; fps: number };
};
type CaptureWindow = { window_id: number; title: string; width: number; height: number };

const phases = {
  starting: 'Starting window recorder…',
  ready: 'Ready to drive the app',
  arming: 'Waiting for the recorder to accept the action…',
  driving: 'Drive the app and check the visible result',
  confirming: 'Checking the result report…',
  holding: 'Holding the confirmed result',
  finalizing: 'Finalizing and checking the recording…',
  cancelling: 'Stopping the recording…',
  succeeded: 'Recording ready for frame review',
  cancelled: 'Recording cancelled',
  failed: 'Recording failed',
};
type Session = {
  id: string; phase: keyof typeof phases; shot: string; planId: string; outcome: string;
  preflight?: { status: 'checking' | 'passed' | 'failed'; elapsedMs?: number };
  steps: Step[]; holdMs: number; frameChecks: FrameCheck[]; finishOnFrameCue: boolean; attemptId?: string; error?: string;
  result?: { capture_artifact_id: string; evidence_artifact_id: string };
};
const active = (session: Session | null) =>
  session !== null && !['succeeded', 'failed', 'cancelled'].includes(session.phase);
const endpoint = '/api/preview-capture';

async function request<T>(suffix = '', data?: Record<string, unknown>): Promise<T> {
  const response = await fetch(endpoint + suffix, data ? {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  } : { cache: 'no-store' });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Capture request failed');
  return result;
}

function TaskSteps({ steps, lastHold, editPlan, checks = [] }: {
  steps: Step[]; lastHold: number; editPlan?: EditPlan; checks?: FrameCheck[];
}) {
  return <ol className="pl-5 space-y-1 list-decimal text-sm text-white/75">
    {steps.map((step, index) => {
      const check = checks.find(item => item.step === step.id);
      const cut = editPlan?.shots?.[index];
      const hold = index === steps.length - 1 ? lastHold : step.holdMs;
      return <li key={step.id}>
        <span className="text-white">{cut?.coverage ?? step.action}</span> {step.visibleResult}
        <span className="text-white/55"> · {cut ? `${cut.durationMs / 1000}s cut · ${cut.leadMs / 1000}s min before result · ` : ''}
          {Math.max(cut ? 500 : 0, hold) / 1000}s hold</span>
        {check && <span className="text-emerald-200" data-frame-check={step.id}
          data-display-unix-ms={check.displayUnixMs} data-observed-unix-ms={check.observedUnixMs}> · Seen in recording</span>}
      </li>;
    })}
  </ol>;
}

export function PreviewCapturePanel({ dirty, onCreateDraft }: {
  dirty: boolean; onCreateDraft: (spec: string, shot: string, artifact: string, marks?: unknown) => void;
}) {
  const [spec, setSpec] = useState('capture.json');
  const [plan, setPlan] = useState<Plan>();
  const [shot, setShot] = useState('');
  const [windows, setWindows] = useState<CaptureWindow[]>([]);
  const [windowId, setWindowId] = useState('');
  const [prepared, setPrepared] = useState(false);
  const [session, setSession] = useState<Session | null>(null);
  const [observations, setObservations] = useState('');
  const [pastCapture, setPastCapture] = useState('');
  const [working, setWorking] = useState('');
  const [error, setError] = useState('');
  const [statusError, setStatusError] = useState('');
  const changes = useRef(0);
  const actionMarksInput = useRef<HTMLInputElement>(null);
  const task = plan?.tasks.find(item => item.shot === shot);
  const matchingCapture = session?.planId === plan?.planId && session?.shot === shot;
  const canCompose = !!task?.steps?.length && task.steps.every(step => !!step.frameCues?.length);
  const availableCapture = matchingCapture ? session?.result?.capture_artifact_id : undefined;
  const recording = active(session);
  const retry = session?.planId === plan?.planId && session?.shot === shot
    && (session?.phase === 'failed' || session?.phase === 'cancelled') ? session?.attemptId : undefined;

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const version = changes.current;
      let next: Session | null = null;
      try {
        next = (await request<{ capture: Session | null }>()).capture;
        if (!stopped && changes.current === version) {
          setSession(next);
          setStatusError('');
        }
      } catch (reason) {
        if (!stopped) setStatusError((reason as Error).message);
      }
      if (!stopped) timer = setTimeout(poll, active(next) ? 80 : 750);
    }
    void poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, []);

  async function perform(label: string, operation: () => Promise<void>) {
    setWorking(label);
    setError('');
    changes.current++;
    try {
      await operation();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      changes.current++;
      setWorking('');
    }
  }

  function createDraft(artifact: string) {
    const file = actionMarksInput.current?.files?.[0];
    if (!file) {
      onCreateDraft(spec, shot, artifact);
      return;
    }
    void perform('Reading reviewed action marks…', async () => {
      let marks: unknown;
      try {
        marks = JSON.parse(await file.text());
        if (!marks || typeof marks !== 'object' || Array.isArray(marks)) throw new Error();
      } catch {
        throw new Error('Choose a valid JSON file containing the reviewed action marks.');
      }
      onCreateDraft(spec, shot, artifact, marks);
    });
  }

  function observe(action: 'action' | 'result' | 'cancel') {
    if (!session) return;
    void perform('Sending observation…', async () => {
      const data: Record<string, unknown> = { action, session: session.id };
      if (action === 'result') {
        data.checkpoint = session.outcome;
        if (session.steps.length) data.observations = JSON.parse(observations);
      }
      setSession(await request<Session>('', data));
    });
  }

  return <details className="p-4 rounded-xl border border-white/10 bg-white/5">
    <summary className="cursor-pointer font-semibold">Capture a shot{recording ? ' · In progress' : ''}</summary>
    <div className="mt-4 space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-white/70">Capture specification
          <input value={spec} disabled={recording || !!working} onChange={event => {
            setSpec(event.target.value); setPlan(undefined); setPrepared(false); setWindows([]); setWindowId(''); setPastCapture('');
          }} />
        </label>
        <button type="button" disabled={recording || !!working || !spec.trim()} onClick={() => void perform(
          'Loading capture plan…', async () => {
            const loaded = await request<Plan>('/plan?spec=' + encodeURIComponent(spec));
            setPlan(loaded); setShot(loaded.tasks[0].shot); setPrepared(false); setWindows([]); setWindowId(''); setPastCapture('');
          },
        )}>Load capture plan</button>
      </div>
      {plan && task && <div className="space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-white/70">Planned shot
            <select value={shot} disabled={recording || !!working} onChange={event => {
              setShot(event.target.value); setPrepared(false); setPastCapture('');
            }}>
              {plan.tasks.map(item => <option key={item.shot} value={item.shot}>{item.shot}</option>)}
            </select>
          </label>
          <p className="text-xs text-white/65">{plan.variant} · {plan.application.bundleId}
            {' · '}{plan.application.width} × {plan.application.height} · {plan.application.fps} fps
          </p>
        </div>
        <p className="text-sm text-white/75">{task.intent.startState} <span className="text-white/55">· {task.fixture}</span></p>
        {task.reason && <p className="text-sm text-white/65">{task.reason}</p>}
        {task.editPlan && <p className="text-sm font-medium text-white">{task.editPlan.durationMs / 1000}s footage plan
          {task.editPlan.strategy === 'evidence' ? ' · Frame-directed draft' : task.editPlan.continuous && ' · Continuous take'}</p>}
        {task.editPlan?.brief && <p className="text-sm text-white/75">{task.editPlan.brief}</p>}
        {!!task.steps?.length ? <TaskSteps steps={task.steps} lastHold={task.holdMs} editPlan={task.editPlan}
          checks={matchingCapture ? session?.frameChecks : undefined} />
          : <p className="text-sm text-white/75">{task.intent.action} {task.intent.result}</p>}
        {canCompose && !recording && <label className="text-xs text-white/70">
          Reviewed action marks (JSON, optional with aligned input)
          <input key={plan.planId + ':' + shot} ref={actionMarksInput} type="file"
            accept=".json,application/json" disabled={dirty || !!working} />
        </label>}
        {canCompose && !recording && (availableCapture ?
          <button type="button" className="primary" disabled={dirty || !!working}
            onClick={() => createDraft(availableCapture)}>Create review draft</button>
          : <details className="text-sm">
            <summary className="cursor-pointer">Use a saved recording</summary>
            <div className="mt-2 flex flex-wrap items-end gap-3">
              <label className="text-xs text-white/70">Managed capture ID
                <input value={pastCapture} maxLength={32} onChange={event => setPastCapture(event.target.value.trim())} />
              </label>
              <button type="button" className="primary" disabled={dirty || !!working || !/^[a-f0-9]{32}$/.test(pastCapture)}
                onClick={() => createDraft(pastCapture)}>Create review draft</button>
            </div>
          </details>)}
        <div className="flex flex-wrap items-end gap-3">
          <button type="button" disabled={recording || !!working} onClick={() => void perform(
            'Finding app windows…', async () => {
              const result = await request<{ windows: CaptureWindow[] }>('', { action: 'windows', spec, planId: plan.planId });
              setWindows(result.windows); setWindowId(''); setPrepared(false);
              if (!result.windows.length) setError('Open the planned app window and find windows again.');
            },
          )}>Find app windows</button>
          {windows.length > 0 && <label className="text-xs text-white/70">App window
            <select value={windowId} disabled={recording || !!working} onChange={event => {
              setWindowId(event.target.value); setPrepared(false);
            }}>
              <option value="">Select window</option>
              {windows.map(item => <option key={item.window_id} value={item.window_id}>
                {item.title || 'Untitled window'} · {item.window_id} · {Math.round(item.width)} × {Math.round(item.height)} pt
              </option>)}
            </select>
          </label>}
        </div>
        {windowId && <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={prepared} disabled={recording || !!working}
              onChange={event => setPrepared(event.target.checked)} /> Starting state verified
          </label>
          <button type="button" className="primary" disabled={!prepared || dirty || recording || !!working}
            onClick={() => void perform('Opening recorder…', async () => {
              setSession(await request<Session>('', { action: 'start', spec, planId: plan.planId, shot,
                windowId: Number(windowId), ready: task.ready, confirm: 'RECORD', retake: task.status === 'reuse',
                ...(retry ? { retryOf: retry } : {}) }));
              setPrepared(false); setObservations('');
            })}>{retry ? 'Retry recording' : task.status === 'reuse' ? 'Record another take' : 'Record shot'}</button>
        </div>}
      </div>}
      {working && <p className="text-sm text-indigo-200" role="status">{working}</p>}
      {(error || statusError) && <p className="text-sm text-red-200" role="alert">{error || statusError}</p>}
      {session && <div className="space-y-3 border-t border-white/10 pt-3">
        <p className="text-sm text-indigo-200" role="status">{session.phase === 'starting' && session.preflight?.status === 'checking'
          ? 'Checking the selected window with a short recording' : phases[session.phase]}</p>
        {session.error && session.phase !== 'cancelled' && <p className="text-sm text-red-200" role="alert">{session.error}</p>}
        {recording && (!plan || session.planId !== plan.planId || session.shot !== shot) && !!session.steps.length &&
          <TaskSteps steps={session.steps} lastHold={session.holdMs} checks={session.frameChecks} />}
        {session.phase === 'driving' && !session.finishOnFrameCue && session.steps.length > 0 && <details>
          <summary className="cursor-pointer text-sm">Agent observations</summary>
          <label className="text-xs text-white/70">Step observations
            <textarea rows={3} value={observations} onChange={event => setObservations(event.target.value)} />
          </label>
        </details>}
        <div className="flex flex-wrap gap-3">
          {session.phase === 'ready' && <button type="button" className="primary" disabled={!!working}
            onClick={() => observe('action')}>Begin task</button>}
          {session.phase === 'driving' && !session.finishOnFrameCue && <button type="button" className="primary"
            disabled={!!working || (session.steps.length > 0 && !observations.trim())}
            onClick={() => observe('result')}>Confirm visible result</button>}
          {recording && !['finalizing', 'cancelling'].includes(session.phase) &&
            <button type="button" disabled={!!working} onClick={() => observe('cancel')}>Cancel recording</button>}
        </div>
        {session.result && <div className="space-y-2">
          <video aria-label="Captured shot" className="w-full max-w-xl" controls muted playsInline preload="metadata"
            src={endpoint + '/' + session.id + '/video'} />
          <p className="break-all text-xs text-white/60">Capture ID {session.result.capture_artifact_id}</p>
        </div>}
      </div>}
    </div>
  </details>;
}
