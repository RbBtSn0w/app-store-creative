import { expect, test } from 'vitest';
import { matchingBeat } from './PreviewWorkspace';

test('aligns the result rather than the elapsed time across device and language variants', () => {
  const mac = { outputStartMs: 1000, resultOutputMs: 5000, outputEndMs: 9000 };
  const phone = { outputStartMs: 400, resultOutputMs: 8400, outputEndMs: 11400 };
  expect(matchingBeat(mac, phone, 5000)).toBe(8400);
  expect(matchingBeat(mac, phone, 3000)).toBe(4400);
  expect(matchingBeat(mac, phone, 7000)).toBe(9900);
});
