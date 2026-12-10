import { expect, test } from 'vitest';
import type { CreativeConfig } from './types';
import { reconcilePreviewConfig } from './project';
import { frameSeekSeconds, matchingBeat, outputFrameAt } from './PreviewWorkspace';

test('aligns the result rather than the elapsed time across device and language variants', () => {
  const mac = { outputStartMs: 1000, resultOutputMs: 5000, outputEndMs: 9000 };
  const phone = { outputStartMs: 400, resultOutputMs: 8400, outputEndMs: 11400 };
  expect(matchingBeat(mac, phone, 5000)).toBe(8400);
  expect(matchingBeat(mac, phone, 3000)).toBe(4400);
  expect(matchingBeat(mac, phone, 7000)).toBe(9900);
});

test('selects the displayed frame on the final clock, including the last frame', () => {
  const plan = { fps: 30, duration: 24 };
  expect(outputFrameAt(1000 / 30, plan)).toBe(1);
  expect(outputFrameAt(33, plan)).toBe(0);
  expect(outputFrameAt(23000, plan)).toBe(690);
  expect(outputFrameAt(24000, plan)).toBe(719);
});

test('a rounded browser seek stays inside the selected composed frame', () => {
  const plan = { fps: 30, duration: 15 };
  const browserTimeMs = Math.round(frameSeekSeconds(418, plan.fps) * 1_000_000) / 1000;
  expect(outputFrameAt(browserTimeMs, plan)).toBe(418);
});

test('keeps a screenshot edit made while the applied preview configuration is loading', () => {
  const before: CreativeConfig = {
    project: { id: 'fixture', name: 'Fixture', bundleId: 'com.example.fixture' },
    targets: ['mac_16_10'], theme: { background: { type: 'solid', colors: ['#000000'] } }, cards: [{ id: 'hero', headline: 'Original' }],
    previewStory: { id: 'before' },
  };
  const reloaded = { ...before, previewStory: { id: 'applied' } };
  const draft = { ...before, cards: [{ id: 'hero', headline: 'New draft headline' }] };
  expect(reconcilePreviewConfig(before, draft, reloaded)).toEqual({
    ...reloaded, cards: draft.cards,
  });
  expect(() => reconcilePreviewConfig(before, draft, { ...reloaded, cards: [] })).toThrow(
    'Project changed outside this tab',
  );
});
