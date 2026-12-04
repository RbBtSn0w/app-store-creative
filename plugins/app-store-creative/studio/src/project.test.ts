import { describe, expect, it } from 'vitest';
import { cardsForTarget, createTextCard, creativeImportVariantChange, creativeTargetConflict, defaultCardLayout, resolveCard, toggleCreativeTarget, updateVariant, validateImportFileCount } from './project';
import { publishingPlatformForTarget, targetPlatform, type CreativeConfig } from './types';

const config: CreativeConfig = {
  project: { id: 'demo', name: 'Demo', bundleId: 'com.example.demo', defaultLocale: 'en-US', locales: ['en-US', 'zh-Hans'] },
  targets: ['iphone_6_9', 'mac_16_10'], theme: { background: { type: 'solid', colors: ['#111'] } },
  cards: [{ id: 'hero', headline: 'English', screenshot: '/phone.png', variants: {
    mac_16_10: { screenshot: '/desktop.png', layout: 'mac_native_hero', localizations: {
      'zh-Hans': { headline: 'Chinese desktop', screenshot: '/desktop-zh.png', subheadline: '' },
    } },
  } }],
};

describe('reviewed target and locale assignments', () => {
  it('edits direct default-language target copy without changing shared copy', () => {
    const existing = structuredClone(config);
    Object.assign(existing.cards[0].variants!.mac_16_10!, { headline: 'Mac title', subheadline: '' });
    const edited = updateVariant(existing, 'hero', 'mac_16_10', 'en-US', { headline: 'New Mac', subheadline: 'Mac subtitle' });
    expect(resolveCard(edited, edited.cards[0], 'mac_16_10', 'en-US')).toMatchObject({ headline: 'New Mac', subheadline: 'Mac subtitle' });
    expect(edited.cards[0].headline).toBe('English');
    expect(edited.cards[0].subheadline).toBeUndefined();
    expect(edited.cards[0].variants!.mac_16_10!.localizations?.['en-US']).toBeUndefined();
  });
  it('routes each default-language field to its effective owner', () => {
    const existing = structuredClone(config);
    Object.assign(existing.cards[0].variants!.mac_16_10!, { headline: 'Mac title', subheadline: 'Mac subtitle' });
    existing.localizations = { 'en-US': { hero: { headline: '' } } };
    const edited = updateVariant(existing, 'hero', 'mac_16_10', 'en-US', { headline: 'Localized title', subheadline: '' });
    expect(edited.cards[0].headline).toBe('English');
    expect(edited.cards[0].subheadline).toBeUndefined();
    expect(edited.cards[0].variants!.mac_16_10!.headline).toBe('Mac title');
    expect(edited.cards[0].variants!.mac_16_10!.subheadline).toBe('');
    expect(resolveCard(edited, edited.cards[0], 'mac_16_10', 'en-US')).toMatchObject({ headline: 'Localized title', subheadline: '' });
  });
  it('does not let an unrelated locale capture override take ownership of shared text', () => {
    const existing = structuredClone(config);
    existing.localizations = { 'en-US': { hero: { screenshot: '/localized.png' } } };
    const edited = updateVariant(existing, 'hero', 'mac_16_10', 'en-US', { headline: 'Shared edit' });
    expect(edited.cards[0].headline).toBe('Shared edit');
    expect(edited.cards[0].variants!.mac_16_10!.localizations?.['en-US'] || {}).not.toHaveProperty('headline');
  });
  it.each(['target', 'project'])('edits existing %s default-language overrides', scope => {
    const existing = structuredClone(config);
    const fields = { headline: 'Old text', screenshot: '/old.png' };
    if (scope === 'target') existing.cards[0].variants!.mac_16_10!.localizations!['en-US'] = fields;
    else existing.localizations = { 'en-US': { hero: fields } };
    const edited = updateVariant(existing, 'hero', 'mac_16_10', 'en-US', {
      headline: 'New text', subheadline: '', screenshot: '/new.png',
    });
    const resolved = resolveCard(edited, edited.cards[0], 'mac_16_10', 'en-US');
    expect(resolved.headline).toBe('New text');
    expect(resolved.screenshot).toBe('/new.png');
    expect(resolved.subheadline).toBe('');
    expect(resolveCard(existing, existing.cards[0], 'mac_16_10', 'en-US').headline).toBe('Old text');
  });
  it('resolves the actual target capture and preserves deliberately empty optional copy', () => {
    const card = resolveCard(config, config.cards[0], 'mac_16_10', 'zh-Hans');
    expect(card.screenshot).toBe('/desktop-zh.png');
    expect(card.subheadline).toBe('');
    expect(card.layout).toBe('mac_native_hero');
  });
  it('editing Chinese desktop copy does not alter English or phone copy', () => {
    const edited = updateVariant(config, 'hero', 'mac_16_10', 'zh-Hans', { headline: 'New Chinese' });
    expect(resolveCard(edited, edited.cards[0], 'mac_16_10', 'en-US').headline).toBe('English');
    expect(resolveCard(edited, edited.cards[0], 'iphone_6_9', 'en-US').screenshot).toBe('/phone.png');
    expect(resolveCard(config, config.cards[0], 'mac_16_10', 'zh-Hans').headline).toBe('Chinese desktop');
  });
  it('keeps default copy shared across targets after sequential edits', () => {
    const first = updateVariant(config, 'hero', 'mac_16_10', 'en-US', { headline: 'First edit' });
    const second = updateVariant(first, 'hero', 'iphone_6_9', 'en-US', { headline: 'Latest edit' });
    expect(second.cards[0].variants?.mac_16_10).not.toHaveProperty('headline');
    expect(resolveCard(second, second.cards[0], 'mac_16_10', 'en-US').headline).toBe('Latest edit');
  });
  it('updates deviceOffset scoped to target without polluting other targets', () => {
    const edited = updateVariant(config, 'hero', 'iphone_6_9', 'en-US', {
      deviceOffset: { scale: 1.05, rotate: -5, rotateX: 10 },
    });
    const phoneCard = resolveCard(edited, edited.cards[0], 'iphone_6_9', 'en-US');
    const macCard = resolveCard(edited, edited.cards[0], 'mac_16_10', 'en-US');

    expect(phoneCard.deviceOffset).toEqual({ scale: 1.05, rotate: -5, rotateX: 10 });
    expect(macCard.deviceOffset).toBeUndefined();
  });
  it('merges card-level baseline offset with target-specific variant offset', () => {
    const withBase: CreativeConfig = {
      ...config,
      cards: [{
        ...config.cards[0],
        deviceOffset: { x: 0, y: 20, scale: 1.0 },
      }],
    };
    const edited = updateVariant(withBase, 'hero', 'mac_16_10', 'en-US', {
      deviceOffset: { rotate: 2, scale: 1.08 },
    });
    const macCard = resolveCard(edited, edited.cards[0], 'mac_16_10', 'en-US');
    expect(macCard.deviceOffset).toEqual({ x: 0, y: 20, scale: 1.08, rotate: 2 });
    expect(edited.cards[0].variants?.mac_16_10?.deviceOffset).toEqual({ rotate: 2, scale: 1.08 });
  });
  it('updates customBackground on the card', () => {
    const edited = updateVariant(config, 'hero', 'mac_16_10', 'en-US', {
      customBackground: { type: 'gradient', colors: ['#000', '#fff'], angle: 90 },
    });
    expect(edited.cards[0].customBackground).toEqual({ type: 'gradient', colors: ['#000', '#fff'], angle: 90 });
  });
  it('resolves variant headline and subheadline when specified', () => {
    const withVariantCopy: CreativeConfig = {
      ...config,
      cards: [{
        ...config.cards[0],
        variants: {
          mac_16_10: {
            headline: 'Mac Hero Headline',
            subheadline: 'Mac Hero Subheadline',
          },
        },
      }],
    };
    const resolved = resolveCard(withVariantCopy, withVariantCopy.cards[0], 'mac_16_10', 'en-US');
    expect(resolved.headline).toBe('Mac Hero Headline');
    expect(resolved.subheadline).toBe('Mac Hero Subheadline');
  });
  it('selects appropriate defaultCardLayout for landscape, iPhone Duo, Mac, App Clip, and Creative targets', () => {
    expect(defaultCardLayout('mac_16_10')).toBe('mac_native_hero');
    expect(defaultCardLayout('app_clip_header')).toBe('app_clip_banner');
    expect(defaultCardLayout('ios_product_page_header')).toBe('header_billboard');
    expect(defaultCardLayout('ios_header_search_universal')).toBe('header_billboard');
    expect(defaultCardLayout('ios_search_results')).toBe('search_showcase');
    expect(defaultCardLayout('iphone_6_9_landscape')).toBe('landscape_hero');
    expect(defaultCardLayout('ipad_13_landscape')).toBe('landscape_hero');
    expect(defaultCardLayout('iphone_duo_inner_landscape')).toBe('landscape_hero');
    expect(defaultCardLayout('iphone_duo_outer')).toBe('phone_bottom');
    expect(defaultCardLayout('iphone_duo_inner')).toBe('phone_bottom');
  });
  it('filters cards by optional card.targets scoping and requires explicit binding for creative placements', () => {
    const scoped: CreativeConfig = {
      ...config,
      targets: ['iphone_6_9_landscape', 'app_clip_header', 'ios_product_page_header', 'ios_search_results'],
      cards: [
        { id: 'store-1', headline: 'Store 1', targets: ['iphone_6_9_landscape'] },
        { id: 'clip-1', headline: 'Clip 1', targets: ['app_clip_header'] },
        { id: 'header-1', headline: 'Header Hero', targets: ['ios_product_page_header'] },
        { id: 'shared', headline: 'Shared' },
      ],
    };
    expect(cardsForTarget(scoped, 'iphone_6_9_landscape').map(c => c.id)).toEqual(['store-1', 'shared']);
    expect(cardsForTarget(scoped, 'app_clip_header').map(c => c.id)).toEqual(['clip-1', 'shared']);
    expect(cardsForTarget(scoped, 'ios_product_page_header').map(c => c.id)).toEqual(['header-1']);
    expect(cardsForTarget(scoped, 'ios_search_results').map(c => c.id)).toEqual([]);
    expect(targetPlatform('ios_product_page_header')).toBe('IOS');
    expect(targetPlatform('ios_search_results')).toBe('IOS');
    expect(targetPlatform('iphone_6_9_landscape')).toBe('IOS');
    expect(targetPlatform('mac_16_10')).toBe('MAC_OS');
    expect(targetPlatform('google_play_phone')).toBe('ANDROID');
  });
  it('supports locale-level previewVideo alongside card copy without colliding with card resolution', () => {
    const withPreview = structuredClone(config);
    withPreview.localizations = {
      'zh-Hans': {
        previewVideo: { enabled: true, source: 'zh.mov' },
        hero: { headline: '中文标题' },
      },
    };
    expect(resolveCard(withPreview, withPreview.cards[0], 'iphone_6_9', 'zh-Hans').headline).toBe('中文标题');
  });
  it('resolves publishingPlatformForTarget only for configured platforms in multi-platform mode', () => {
    const multi: CreativeConfig = {
      ...config,
      targets: ['iphone_6_9', 'mac_16_10', 'google_play_phone'],
      publishing: { platforms: { IOS: { version: '1.0' }, MAC_OS: { version: '2.0' } } },
    };
    const singleMap: CreativeConfig = {
      ...config,
      targets: ['iphone_6_9', 'mac_16_10'],
      publishing: { platforms: { IOS: { version: '1.0' } } },
    };
    expect(publishingPlatformForTarget(multi, 'iphone_6_9')).toBe('IOS');
    expect(publishingPlatformForTarget(multi, 'mac_16_10')).toBe('MAC_OS');
    expect(publishingPlatformForTarget(multi, 'google_play_phone')).toBeUndefined();
    expect(publishingPlatformForTarget(singleMap, 'iphone_6_9')).toBe('IOS');
    expect(publishingPlatformForTarget(singleMap, 'mac_16_10')).toBeUndefined();
    expect(publishingPlatformForTarget(config, 'iphone_6_9')).toBeUndefined();
  });

  it('prevents combining universal and dedicated Header/Search targets', () => {
    expect(creativeTargetConflict(['ios_product_page_header', 'ios_search_results'])).toBeNull();
    expect(creativeTargetConflict(['ios_header_search_universal', 'ios_product_page_header'])).toContain('ios_header_search_universal');

    const switchedToUniversal = toggleCreativeTarget(
      ['iphone_6_9', 'ios_product_page_header', 'ios_search_results'],
      'ios_header_search_universal',
      true,
    );
    expect(switchedToUniversal.targets).toEqual(['iphone_6_9', 'ios_header_search_universal']);
    expect(switchedToUniversal.notice).toContain('Universal Header & Search');

    const switchedToDedicated = toggleCreativeTarget(
      ['iphone_6_9', 'ios_header_search_universal'],
      'ios_search_results',
      true,
    );
    expect(switchedToDedicated.targets).toEqual(['iphone_6_9', 'ios_search_results']);
    expect(switchedToDedicated.notice).toContain('ios_search_results');
  });

  it('resolves localized auxiliaryScreenshot and badges on creative variants', () => {
    const withAux: CreativeConfig = {
      ...config,
      targets: ['ios_product_page_header'],
      cards: [
        {
          id: '07-header',
          targets: ['ios_product_page_header'],
          headline: 'Default',
          screenshot: '/default.png',
          auxiliaryScreenshot: '/aux-en.png',
          badges: ['EN Badge'],
          variants: {
            ios_product_page_header: {
              localizations: {
                'zh-Hans': {
                  headline: '中文',
                  auxiliaryScreenshot: '/aux-zh.png',
                  badges: ['中文标签'],
                },
              },
            },
          },
        },
      ],
    };
    const resolvedZh = resolveCard(withAux, withAux.cards[0], 'ios_product_page_header', 'zh-Hans');
    expect(resolvedZh.auxiliaryScreenshot).toBe('/aux-zh.png');
    expect(resolvedZh.badges).toEqual(['中文标签']);
  });

  it('rejects multi-file imports on single-slot creative targets and keeps text cards pure_text', () => {
    expect(validateImportFileCount('ios_product_page_header', 2)).toContain('only 1 capture');
    expect(validateImportFileCount('ios_search_results', 1)).toBeNull();
    expect(validateImportFileCount('iphone_6_9', 3)).toBeNull();

    const textCard = createTextCard(config, 'iphone_6_9', 'text-1');
    expect(textCard.layout).toBe('pure_text');
    expect(textCard.targets).toBeUndefined();

    const creativeTextCard = createTextCard(config, 'ios_product_page_header', 'text-2');
    expect(creativeTextCard.layout).toBe('pure_text');
    expect(creativeTextCard.targets).toEqual(['ios_product_page_header']);
  });

  it('switches pure_text creative placement slots to a capture-visible layout on import while leaving standard cards untouched', () => {
    const withTextHeader: CreativeConfig = {
      ...config,
      targets: ['iphone_6_9', 'ios_product_page_header', 'ios_search_results'],
      cards: [
        ...config.cards,
        { id: 'hdr-text', headline: 'Header text', layout: 'pure_text', targets: ['ios_product_page_header'] },
        { id: 'srch-keep', headline: 'Search visual', layout: 'search_showcase', targets: ['ios_search_results'] },
        { id: 'phone-text', headline: 'Phone text', layout: 'pure_text' },
      ],
    };

    const hdrChange = creativeImportVariantChange(withTextHeader, 'hdr-text', 'ios_product_page_header', 'en-US', '/hdr.png');
    expect(hdrChange).toEqual({ screenshot: '/hdr.png', layout: 'header_billboard' });
    const hdrUpdated = updateVariant(withTextHeader, 'hdr-text', 'ios_product_page_header', 'en-US', hdrChange);
    expect(resolveCard(hdrUpdated, hdrUpdated.cards.find(c => c.id === 'hdr-text')!, 'ios_product_page_header', 'en-US')).toMatchObject({
      screenshot: '/hdr.png',
      layout: 'header_billboard',
    });

    // Non-pure_text creative slots keep their layout
    expect(creativeImportVariantChange(withTextHeader, 'srch-keep', 'ios_search_results', 'en-US', '/srch.png')).toEqual({
      screenshot: '/srch.png',
    });

    // Non-creative targets stay pure_text
    expect(creativeImportVariantChange(withTextHeader, 'phone-text', 'iphone_6_9', 'en-US', '/phone-new.png')).toEqual({
      screenshot: '/phone-new.png',
    });
  });
});

