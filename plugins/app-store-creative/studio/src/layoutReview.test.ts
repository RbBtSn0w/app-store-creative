import { describe, expect, it } from 'vitest';
import { layoutIssues, classifyPose, creativeCopyIssues } from './layoutReview';

const bounds = { left: 0, top: 0, right: 400, bottom: 870 };
const copy = { left: 30, top: 40, right: 370, bottom: 120 };

describe('preview and export layout review', () => {
  it('accepts wrapped text within its canvas and clear device bounds', () => {
    expect(layoutIssues(bounds, [copy], copy, { left: 30, top: 150, right: 370, bottom: 900 })).toEqual([]);
  });
  it('rejects text extending below the canvas', () => {
    expect(layoutIssues(bounds, [{ ...copy, bottom: 900 }])).toContain('Text is clipped; shorten the copy or select another layout');
  });
  it('detects a transformed device overlapping text despite a clear reserved region', () => {
    expect(layoutIssues(bounds, [copy], copy, { left: 30, top: 110, right: 370, bottom: 830 })).toContain('Copy overlaps the device; shorten the copy or select another layout');
  });
  it('accepts side-by-side copy and device regardless of vertical alignment', () => {
    expect(layoutIssues(bounds, [copy], { ...copy, right: 150 }, { left: 160, top: 30, right: 380, bottom: 320 })).toEqual([]);
  });
  it('ignores subpixel contact / slight 3D bounding box projection under 4px', () => {
    expect(layoutIssues(bounds, [copy], copy, { left: 30, top: 118, right: 370, bottom: 830 })).toEqual([]);
  });
  it('flags copy extending outside the Art Safe Area on creative header and search placements', () => {
    const canvas = { left: 0, top: 0, right: 1920, bottom: 823 };
    const safeArea = { left: 548.5, top: 246.5, right: 1371.5, bottom: 577 };
    expect(layoutIssues(canvas, [{ left: 600, top: 280, right: 1200, bottom: 360 }], undefined, undefined, safeArea)).toEqual([]);
    expect(layoutIssues(canvas, [{ left: 300, top: 280, right: 1200, bottom: 360 }], undefined, undefined, safeArea)).toContain(
      'Copy extends outside the Art Safe Area and may be cropped across orientations'
    );
  });
  it('detects prohibited pricing, URLs, and competitor platform mentions in creative copy', () => {
    expect(creativeCopyIssues('Instant AI Note Search', 'Private on-device workspace')).toEqual([]);
    const issues = creativeCopyIssues('50% OFF — $9.99 at https://example.com', 'Also on Google Play');
    expect(issues.length).toBeGreaterThanOrEqual(3);
  });
});

describe('classifyPose', () => {
  it('identifies hero 3D pose preset', () => {
    expect(classifyPose({ rotateX: 4, rotateY: 0, rotate: 0, scale: 1.05, y: 15 })).toBe('hero');
  });

  it('identifies inward gaze pose preset with either positive or negative yaw', () => {
    expect(classifyPose({ rotateX: 4, rotateY: 8, rotate: -2, scale: 1.02 })).toBe('gaze');
    expect(classifyPose({ rotateX: 4, rotateY: -8, rotate: 2, scale: 1.02 })).toBe('gaze');
  });

  it('distinguishes grounded pose from flat pose based on scale', () => {
    expect(classifyPose({ rotateX: 0, rotateY: 0, rotate: 0, scale: 0.95 })).toBe('grounded');
    expect(classifyPose({ rotateX: 0, rotateY: 0, rotate: 0, scale: 1.0 })).toBe('flat');
    expect(classifyPose()).toBe('flat');
  });

  it('classifies unaligned arbitrary transforms as custom', () => {
    expect(classifyPose({ rotateX: 12, rotateY: 5, scale: 1.15 })).toBe('custom');
  });
});

describe('creativeCopyIssues', () => {
  it('detects prohibited pricing, URLs, and platform claims in badges as well as headlines', () => {
    expect(creativeCopyIssues('Every Key Brings a Friend', 'Clean copy', ['26 Animals', 'Local-First'])).toEqual([]);
    expect(creativeCopyIssues('Every Key Brings a Friend', 'Clean copy', ['50% off today'])).toEqual([
      'Header/Search compliance: remove pricing, discounts, or trial offers',
    ]);
    expect(creativeCopyIssues('Every Key Brings a Friend', 'Clean copy', ['visit example.com'])).toEqual([
      'Header/Search compliance: remove external URLs or web domains',
    ]);
  });
});
