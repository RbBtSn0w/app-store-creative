import type { CardOffset } from './types';

export type Region = Pick<DOMRect, 'left' | 'top' | 'right' | 'bottom'>;

export function classifyPose(cur?: Partial<CardOffset>): 'hero' | 'gaze' | 'grounded' | 'flat' | 'custom' {
  if (!cur) return 'flat';
  const rx = cur.rotateX ?? 0;
  const ry = cur.rotateY ?? 0;
  const r = cur.rotate ?? 0;
  const s = cur.scale ?? 1.0;

  if (rx === 4 && ry === 0 && r === 0 && Math.abs(s - 1.05) < 0.02) return 'hero';
  if (rx === 4 && (ry === 8 || ry === -8 || ry === 6 || ry === -6)) return 'gaze';
  if (rx === 0 && ry === 0 && r === 0 && Math.abs(s - 0.95) < 0.02) return 'grounded';
  if (rx === 0 && ry === 0 && r === 0 && Math.abs(s - 1.0) < 0.02) return 'flat';
  return 'custom';
}

const CREATIVE_PRICE_RE = /(?:[$€£¥]\s*\d+(?:[.,]\d{1,2})?|\b(?:USD|EUR|GBP|CNY|JPY)\s*\d+\b|\b\d{1,2}\s*%\s*off\b|\bfree\s+trial\b|\bhalf\s+price\b|限时免费|半价|立减|\d+(?:\.\d+)?\s*折)/i;
const CREATIVE_URL_RE = /(?:https?:\/\/\S+|\bwww\.[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b|\b[A-Za-z0-9-]+\.(?:com|io|app|net|org|co|ai)(?:\/\S*)?\b)/i;
const CREATIVE_PLATFORM_RE = /(?:\bAndroid\b|\bGoogle\s+Play\b|\bPlay\s+Store\b|\bWindows\s+PC\b)/i;
const CREATIVE_RANKING_RE = /(?:(?:#\s*1|\bNo\.\s*1)\s+(?:App|in\s+the\s+App\s+Store)\b|\bEditor'?s\s+Choice\b)/i;

export function creativeCopyIssues(headline: string, subheadline?: string, badges?: string[]): string[] {
  const badgeParts = Array.isArray(badges) ? badges.filter(b => typeof b === 'string' && b.trim()) : [];
  const combined = [headline, subheadline === 'Add subheadline...' ? '' : subheadline, ...badgeParts].filter(Boolean).join(' ').trim();
  if (!combined) return [];
  const findings: string[] = [];
  if (CREATIVE_PRICE_RE.test(combined)) {
    findings.push('Header/Search compliance: remove pricing, discounts, or trial offers');
  }
  if (CREATIVE_URL_RE.test(combined)) {
    findings.push('Header/Search compliance: remove external URLs or web domains');
  }
  if (CREATIVE_PLATFORM_RE.test(combined)) {
    findings.push('Header/Search compliance: remove competing platform references');
  }
  if (CREATIVE_RANKING_RE.test(combined)) {
    findings.push('Header/Search compliance: remove unverified store ranking or award claims');
  }
  return findings;
}

export function layoutIssues(bounds: Region, texts: Region[], copy?: Region, device?: Region, safeArea?: Region): string[] {
  const findings: string[] = [];
  if (texts.some(text => text.left < bounds.left - 1 || text.right > bounds.right + 1 ||
    text.top < bounds.top - 1 || text.bottom > bounds.bottom + 1)) {
    findings.push('Text is clipped; shorten the copy or select another layout');
  }
  if (safeArea && texts.some(text => text.left < safeArea.left - 2 || text.right > safeArea.right + 2 ||
    text.top < safeArea.top - 2 || text.bottom > safeArea.bottom + 2)) {
    findings.push('Copy extends outside the Art Safe Area and may be cropped across orientations');
  }
  // Allow 4px tolerance to prevent false positives from 3D drop-shadows and projection bounds
  if (copy && device && copy.left < device.right - 4 && copy.right > device.left + 4 &&
    copy.top < device.bottom - 4 && copy.bottom > device.top + 4) {
    findings.push('Copy overlaps the device; shorten the copy or select another layout');
  }
  return findings;
}

export function reviewCard(element: Element): string[] {
  const texts = Array.from(element.querySelectorAll('h2, p, [data-creative-badge]'));
  const innerContent = element.querySelector('[data-native-window="true"] img, [data-device-frame] .overflow-hidden, [data-device-frame]');
  const safeArea = element.querySelector('[data-safe-area]')?.getBoundingClientRect();
  const findings = layoutIssues(element.getBoundingClientRect(), texts.map(text => text.getBoundingClientRect()),
    element.querySelector('[data-copy-region]')?.getBoundingClientRect(),
    innerContent?.getBoundingClientRect(),
    safeArea);
  const headlineText = element.querySelector('h2')?.textContent?.trim() || '';
  const subText = element.querySelector('p')?.textContent?.trim() || '';
  const badgeTexts = Array.from(element.querySelectorAll('[data-creative-badge]')).map(el => el.textContent?.trim() || '').filter(Boolean);
  if (!headlineText) findings.push('Enter a headline before exporting');
  if (element.hasAttribute('data-creative-placement')) {
    findings.push(...creativeCopyIssues(headlineText, subText, badgeTexts));
  }
  if (texts.some(text => text.scrollWidth > text.clientWidth + 1)) {
    findings.push('Text exceeds its available width; shorten the copy');
  }
  return findings;
}
