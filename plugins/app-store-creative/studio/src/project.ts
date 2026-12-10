import { isCreativeAssetTarget, type BackgroundConfig, type CardConfig, type CardOffset, type CreativeConfig, type LocalizedCard, type TargetDevice } from './types';

export function defaultCardLayout(target: TargetDevice): NonNullable<CardConfig['layout']> {
  if (target.startsWith('mac_')) return 'mac_native_hero';
  if (target === 'app_clip_header') return 'app_clip_banner';
  if (target === 'ios_product_page_header' || target === 'ios_header_search_universal') return 'header_billboard';
  if (target === 'ios_search_results') return 'search_showcase';
  if (target === 'google_play_feature_graphic') return 'feature_graphic_banner';
  if (target.endsWith('_landscape')) return 'landscape_hero';
  return 'phone_bottom';
}

export function cardsForTarget(config: CreativeConfig, target: TargetDevice): CardConfig[] {
  if (isCreativeAssetTarget(target)) {
    return config.cards.filter(card => Array.isArray(card.targets) && card.targets.includes(target));
  }
  return config.cards.filter(card => !card.targets?.length || card.targets.includes(target));
}

const DEDICATED_CREATIVE_TARGETS: TargetDevice[] = ['ios_product_page_header', 'ios_search_results'];

export function creativeTargetConflict(targets: TargetDevice[]): string | null {
  const hasUniversal = targets.includes('ios_header_search_universal');
  const dedicated = DEDICATED_CREATIVE_TARGETS.filter(t => targets.includes(t));
  if (hasUniversal && dedicated.length > 0) {
    return `ios_header_search_universal cannot be combined with ${dedicated.join(' or ')}; choose either the Universal 16:9 slot or the dedicated Header/Search targets.`;
  }
  return null;
}

export function toggleCreativeTarget(
  targets: TargetDevice[],
  id: TargetDevice,
  checked: boolean,
): { targets: TargetDevice[]; notice?: string } {
  if (!checked) {
    return { targets: targets.filter(value => value !== id) };
  }
  if (id === 'ios_header_search_universal') {
    const removed = DEDICATED_CREATIVE_TARGETS.filter(t => targets.includes(t));
    const next = targets.filter(value => value !== id && !DEDICATED_CREATIVE_TARGETS.includes(value));
    return {
      targets: [...next, id],
      ...(removed.length
        ? { notice: `Replaced ${removed.join(', ')} with Universal Header & Search (16:9).` }
        : {}),
    };
  }
  if (DEDICATED_CREATIVE_TARGETS.includes(id)) {
    const hadUniversal = targets.includes('ios_header_search_universal');
    const next = targets.filter(value => value !== id && value !== 'ios_header_search_universal');
    return {
      targets: [...next, id],
      ...(hadUniversal
        ? { notice: `Replaced Universal Header & Search with dedicated ${id}.` }
        : {}),
    };
  }
  return { targets: targets.includes(id) ? targets : [...targets, id] };
}

function localeCardEntry(config: CreativeConfig, cardId: string, locale: string): LocalizedCard {
  if (cardId === 'previewVideo') return {};
  const entry = config.localizations?.[locale]?.[cardId];
  return (entry && !('enabled' in entry || 'source' in entry || 'targets' in entry) ? entry : {}) as LocalizedCard;
}

export function localizedFields(config: CreativeConfig, card: CardConfig, target: TargetDevice, locale: string): LocalizedCard {
  return { ...localeCardEntry(config, card.id, locale), ...card.variants?.[target]?.localizations?.[locale] };
}

export function resolveCard(config: CreativeConfig, card: CardConfig, target: TargetDevice, locale: string): CardConfig {
  const { localizations: _, ...variant } = card.variants?.[target] || {};
  const localized = localizedFields(config, card, target, locale);
  const deviceOffset = (variant.deviceOffset || card.deviceOffset)
    ? { ...(card.deviceOffset || {}), ...(variant.deviceOffset || {}) }
    : undefined;
  return { ...card, ...variant,
    headline: localized.headline ?? variant.headline ?? card.headline,
    subheadline: localized.subheadline ?? variant.subheadline ?? card.subheadline,
    screenshot: localized.screenshot ?? variant.screenshot ?? card.screenshot,
    auxiliaryScreenshot: localized.auxiliaryScreenshot ?? variant.auxiliaryScreenshot ?? card.auxiliaryScreenshot,
    badges: localized.badges ?? variant.badges ?? card.badges,
    deviceOffset };
}

export interface VariantMutation extends LocalizedCard {
  layout?: CardConfig['layout'];
  deviceOffset?: CardOffset;
  customBackground?: BackgroundConfig;
}

export function updateVariant(config: CreativeConfig, id: string, target: TargetDevice, locale: string,
  change: VariantMutation): CreativeConfig {
  return { ...config, cards: config.cards.map(card => {
    if (card.id !== id) return card;
    const variant = card.variants?.[target] || {};
    const { layout, deviceOffset, customBackground, ...text } = change;
    const isDefault = locale === (config.project.defaultLocale || 'en-US');
    const localized = localizedFields(config, card, target, locale);
    const defaultCopy: LocalizedCard = {};
    const directCopy: LocalizedCard = {};
    const localeCopy: LocalizedCard = {};
    for (const field of ['headline', 'subheadline', 'screenshot'] as const) {
      if (text[field] === undefined) continue;
      if (!isDefault || localized[field] !== undefined) localeCopy[field] = text[field];
      else if (field === 'screenshot' || variant[field] !== undefined) directCopy[field] = text[field];
      else defaultCopy[field] = text[field];
    }
    const updatedOffset = deviceOffset
      ? { ...(variant.deviceOffset || {}), ...deviceOffset }
      : variant.deviceOffset;
    const updated = isDefault
      ? { ...variant, ...directCopy, ...(layout ? { layout } : {}), ...(updatedOffset ? { deviceOffset: updatedOffset } : {}), ...(Object.keys(localeCopy).length ? {
          localizations: { ...variant.localizations,
            [locale]: { ...variant.localizations?.[locale], ...localeCopy } },
        } : {}) }
      : { ...variant, ...(layout ? { layout } : {}), ...(updatedOffset ? { deviceOffset: updatedOffset } : {}), localizations: {
        ...variant.localizations, [locale]: { ...variant.localizations?.[locale], ...text },
      } };
    return {
      ...card,
      ...defaultCopy,
      ...(customBackground ? { customBackground } : {}),
      variants: { ...card.variants, [target]: updated },
    };
  }) };
}

export function validateImportFileCount(target: TargetDevice, fileCount: number): string | null {
  if (isCreativeAssetTarget(target) && fileCount > 1) {
    return 'Header and Search Results placements accept only 1 capture at a time.';
  }
  return null;
}

export function createTextCard(
  config: CreativeConfig,
  target: TargetDevice,
  id: string,
): CardConfig {
  const useScoped =
    target === 'app_clip_header' ||
    isCreativeAssetTarget(target) ||
    config.cards.some(c => !!c.targets?.length);
  return {
    id,
    headline: 'Your headline',
    layout: 'pure_text',
    ...(useScoped ? { targets: [target] } : {}),
  };
}

export function creativeImportVariantChange(
  config: CreativeConfig,
  id: string,
  target: TargetDevice,
  locale: string,
  screenshot: string,
): VariantMutation {
  const card = config.cards.find(entry => entry.id === id);
  const activeLayout = card ? resolveCard(config, card, target, locale).layout : undefined;
  return {
    screenshot,
    ...(isCreativeAssetTarget(target) && activeLayout === 'pure_text'
      ? { layout: defaultCardLayout(target) }
      : {}),
  };
}

export function reconcilePreviewConfig(
  before: CreativeConfig, draft: CreativeConfig, reloaded: CreativeConfig,
): CreativeConfig {
  if (draft === before) return reloaded;
  const screenshotConfig = (value: CreativeConfig) => JSON.stringify({ ...value, previewStory: undefined });
  if (screenshotConfig(before) !== screenshotConfig(reloaded)) {
    throw new Error('Project changed outside this tab. Download your draft or reload before saving.');
  }
  return { ...draft, previewStory: reloaded.previewStory };
}
