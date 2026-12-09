export interface ProjectInfo {
  id: string;
  name: string;
  bundleId: string;
  defaultLocale?: string;
  locales?: string[];
}

export type TargetDevice =
  | 'iphone_6_9'
  | 'iphone_6_9_landscape'
  | 'iphone_6_7'
  | 'iphone_6_7_landscape'
  | 'iphone_6_5'
  | 'iphone_6_5_landscape'
  | 'iphone_5_5'
  | 'iphone_5_5_landscape'
  | 'iphone_duo_outer'
  | 'iphone_duo_outer_landscape'
  | 'iphone_duo_inner'
  | 'iphone_duo_inner_landscape'
  | 'ipad_13'
  | 'ipad_13_landscape'
  | 'ipad_12_9'
  | 'ipad_12_9_landscape'
  | 'app_clip_header'
  | 'ios_product_page_header'
  | 'ios_search_results'
  | 'ios_header_search_universal'
  | 'mac_16_10'
  | 'watch_ultra'
  | 'google_play_phone'
  | 'google_play_tablet_7'
  | 'google_play_tablet_10'
  | 'google_play_feature_graphic';

export interface DeviceDimensions {
  width: number;
  height: number;
  displayName: string;
  aspectRatio: string;
}

export const TARGET_DIMENSIONS: Record<TargetDevice, DeviceDimensions> = {
  iphone_6_9: { width: 1320, height: 2868, displayName: 'iPhone 16 Pro Max (6.9")', aspectRatio: '1320/2868' },
  iphone_6_9_landscape: { width: 2868, height: 1320, displayName: 'iPhone 16 Pro Max (6.9" Landscape)', aspectRatio: '2868/1320' },
  iphone_6_7: { width: 1290, height: 2796, displayName: 'iPhone 15 Pro Max (6.7")', aspectRatio: '1290/2796' },
  iphone_6_7_landscape: { width: 2796, height: 1290, displayName: 'iPhone 15 Pro Max (6.7" Landscape)', aspectRatio: '2796/1290' },
  iphone_6_5: { width: 1242, height: 2688, displayName: 'iPhone 11 Pro Max (6.5")', aspectRatio: '1242/2688' },
  iphone_6_5_landscape: { width: 2688, height: 1242, displayName: 'iPhone 11 Pro Max (6.5" Landscape)', aspectRatio: '2688/1242' },
  iphone_5_5: { width: 1242, height: 2208, displayName: 'iPhone 8 Plus (5.5")', aspectRatio: '1242/2208' },
  iphone_5_5_landscape: { width: 2208, height: 1242, displayName: 'iPhone 8 Plus (5.5" Landscape)', aspectRatio: '2208/1242' },
  iphone_duo_outer: { width: 1398, height: 2034, displayName: 'iPhone Duo Outer 5.4"', aspectRatio: '1398/2034' },
  iphone_duo_outer_landscape: { width: 2034, height: 1398, displayName: 'iPhone Duo Outer 5.4" (Landscape)', aspectRatio: '2034/1398' },
  iphone_duo_inner: { width: 2007, height: 2853, displayName: 'iPhone Duo Inner 7.6"', aspectRatio: '2007/2853' },
  iphone_duo_inner_landscape: { width: 2853, height: 2007, displayName: 'iPhone Duo Inner 7.6" (Landscape)', aspectRatio: '2853/2007' },
  ipad_13: { width: 2064, height: 2752, displayName: 'iPad Pro 13" M4', aspectRatio: '2064/2752' },
  ipad_13_landscape: { width: 2752, height: 2064, displayName: 'iPad Pro 13" M4 (Landscape)', aspectRatio: '2752/2064' },
  ipad_12_9: { width: 2048, height: 2732, displayName: 'iPad Pro 12.9"', aspectRatio: '2048/2732' },
  ipad_12_9_landscape: { width: 2732, height: 2048, displayName: 'iPad Pro 12.9" (Landscape)', aspectRatio: '2732/2048' },
  app_clip_header: { width: 1800, height: 1200, displayName: 'App Clip Header Card (3:2)', aspectRatio: '3/2' },
  ios_product_page_header: { width: 3840, height: 1646, displayName: 'iOS Product Page Header (21:9)', aspectRatio: '3840/1646' },
  ios_search_results: { width: 3840, height: 2560, displayName: 'iOS Search Results (3:2)', aspectRatio: '3/2' },
  ios_header_search_universal: { width: 5244, height: 2950, displayName: 'iOS Header & Search Universal (16:9)', aspectRatio: '5244/2950' },
  mac_16_10: { width: 2880, height: 1800, displayName: 'MacBook Pro 16:10', aspectRatio: '16/10' },
  watch_ultra: { width: 410, height: 502, displayName: 'Apple Watch Ultra', aspectRatio: '410/502' },
  google_play_phone: { width: 1080, height: 2400, displayName: 'Google Play Phone (9:20)', aspectRatio: '9/20' },
  google_play_tablet_7: { width: 1200, height: 1920, displayName: 'Google Play 7" Tablet', aspectRatio: '10/16' },
  google_play_tablet_10: { width: 1600, height: 2560, displayName: 'Google Play 10" Tablet', aspectRatio: '10/16' },
  google_play_feature_graphic: { width: 1024, height: 500, displayName: 'Google Play Feature Graphic', aspectRatio: '1024/500' },
};

export type CreativeAssetTarget =
  | 'ios_product_page_header'
  | 'ios_search_results'
  | 'ios_header_search_universal';

export const IOS_CREATIVE_ASSET_TARGETS: readonly CreativeAssetTarget[] = [
  'ios_product_page_header',
  'ios_search_results',
  'ios_header_search_universal',
];

export function isCreativeAssetTarget(target: TargetDevice): target is CreativeAssetTarget {
  return (IOS_CREATIVE_ASSET_TARGETS as readonly string[]).includes(target);
}

export interface SafeAreaBounds {
  left: number;
  top: number;
  width: number;
  height: number;
}

export const CREATIVE_SAFE_AREAS_PHYSICAL: Record<CreativeAssetTarget, SafeAreaBounds> = {
  ios_product_page_header: { left: 1097, top: 493, width: 1646, height: 661 },
  ios_search_results: { left: 836, top: 765, width: 2168, height: 1030 },
  ios_header_search_universal: { left: 1921, top: 660, width: 1402, height: 962 },
};

export type CreativeCropPreview = 'none' | 'iphone_portrait' | 'iphone_landscape' | 'ipad';

export function getCreativeCropBounds(target: TargetDevice, preview: CreativeCropPreview): SafeAreaBounds | undefined {
  if (preview === 'none' || !isCreativeAssetTarget(target)) return undefined;
  const info = getTargetScalingInfo(target);
  const safeArea = info.safeArea;
  if (!safeArea) return undefined;
  const { baseCanvasWidth, baseCanvasHeight } = info;

  let width: number;
  let height: number;
  if (preview === 'iphone_portrait') {
    if (target === 'ios_product_page_header') {
      height = baseCanvasHeight;
      width = Math.min(baseCanvasWidth, Math.max(safeArea.width * 1.12, baseCanvasHeight * 1.35));
    } else {
      height = Math.min(baseCanvasHeight, Math.max(safeArea.height * 1.25, safeArea.width / 1.15));
      width = Math.min(baseCanvasWidth, Math.max(safeArea.width * 1.15, height * 1.15));
    }
  } else if (preview === 'iphone_landscape') {
    width = baseCanvasWidth;
    height = Math.min(baseCanvasHeight, Math.max(safeArea.height * 1.22, baseCanvasWidth / 2.35));
  } else {
    height = Math.min(baseCanvasHeight, Math.max(safeArea.height * 1.35, baseCanvasHeight * 0.88));
    width = Math.min(baseCanvasWidth, Math.max(safeArea.width * 1.25, height * 1.5));
  }

  width = Math.min(baseCanvasWidth, Math.max(safeArea.width, Math.round(width)));
  height = Math.min(baseCanvasHeight, Math.max(safeArea.height, Math.round(height)));

  const centerX = safeArea.left + safeArea.width / 2;
  const centerY = safeArea.top + safeArea.height / 2;
  let left = Math.max(0, Math.min(baseCanvasWidth - width, Math.round(centerX - width / 2)));
  let top = Math.max(0, Math.min(baseCanvasHeight - height, Math.round(centerY - height / 2)));

  if (left > safeArea.left) left = Math.max(0, Math.floor(safeArea.left));
  if (left + width < safeArea.left + safeArea.width) {
    left = Math.max(0, Math.min(left, baseCanvasWidth - width));
  }
  if (top > safeArea.top) top = Math.max(0, Math.floor(safeArea.top));
  if (top + height < safeArea.top + safeArea.height) {
    top = Math.max(0, Math.min(top, baseCanvasHeight - height));
  }

  return { left, top, width, height };
}

export interface TargetScalingInfo {
  baseCanvasWidth: number;
  baseCanvasHeight: number;
  exportScale: number;
  physicalWidth: number;
  physicalHeight: number;
  isMac: boolean;
  isTablet: boolean;
  isFeatureGraphic: boolean;
  isLandscape: boolean;
  isDuoOuter: boolean;
  isDuoInner: boolean;
  isAppClip: boolean;
  isCreativePlacement: boolean;
  safeArea?: SafeAreaBounds;
}

export const TARGET_BASE_SCALING: Record<TargetDevice, { baseCanvasWidth: number; baseCanvasHeight: number; exportScale: number }> = {
  iphone_6_9: { baseCanvasWidth: 440, baseCanvasHeight: 956, exportScale: 3.0 },
  iphone_6_9_landscape: { baseCanvasWidth: 956, baseCanvasHeight: 440, exportScale: 3.0 },
  iphone_6_7: { baseCanvasWidth: 430, baseCanvasHeight: 932, exportScale: 3.0 },
  iphone_6_7_landscape: { baseCanvasWidth: 932, baseCanvasHeight: 430, exportScale: 3.0 },
  iphone_6_5: { baseCanvasWidth: 414, baseCanvasHeight: 896, exportScale: 3.0 },
  iphone_6_5_landscape: { baseCanvasWidth: 896, baseCanvasHeight: 414, exportScale: 3.0 },
  iphone_5_5: { baseCanvasWidth: 414, baseCanvasHeight: 736, exportScale: 3.0 },
  iphone_5_5_landscape: { baseCanvasWidth: 736, baseCanvasHeight: 414, exportScale: 3.0 },
  iphone_duo_outer: { baseCanvasWidth: 466, baseCanvasHeight: 678, exportScale: 3.0 },
  iphone_duo_outer_landscape: { baseCanvasWidth: 678, baseCanvasHeight: 466, exportScale: 3.0 },
  iphone_duo_inner: { baseCanvasWidth: 669, baseCanvasHeight: 951, exportScale: 3.0 },
  iphone_duo_inner_landscape: { baseCanvasWidth: 951, baseCanvasHeight: 669, exportScale: 3.0 },
  ipad_13: { baseCanvasWidth: 516, baseCanvasHeight: 688, exportScale: 4.0 },
  ipad_13_landscape: { baseCanvasWidth: 688, baseCanvasHeight: 516, exportScale: 4.0 },
  ipad_12_9: { baseCanvasWidth: 512, baseCanvasHeight: 683, exportScale: 4.0 },
  ipad_12_9_landscape: { baseCanvasWidth: 683, baseCanvasHeight: 512, exportScale: 4.0 },
  app_clip_header: { baseCanvasWidth: 600, baseCanvasHeight: 400, exportScale: 3.0 },
  ios_product_page_header: { baseCanvasWidth: 1920, baseCanvasHeight: 823, exportScale: 2.0 },
  ios_search_results: { baseCanvasWidth: 960, baseCanvasHeight: 640, exportScale: 4.0 },
  ios_header_search_universal: { baseCanvasWidth: 2622, baseCanvasHeight: 1475, exportScale: 2.0 },
  mac_16_10: { baseCanvasWidth: 720, baseCanvasHeight: 450, exportScale: 4.0 },
  watch_ultra: { baseCanvasWidth: 205, baseCanvasHeight: 251, exportScale: 2.0 },
  google_play_phone: { baseCanvasWidth: 360, baseCanvasHeight: 800, exportScale: 3.0 },
  google_play_tablet_7: { baseCanvasWidth: 400, baseCanvasHeight: 640, exportScale: 3.0 },
  google_play_tablet_10: { baseCanvasWidth: 400, baseCanvasHeight: 640, exportScale: 4.0 },
  google_play_feature_graphic: { baseCanvasWidth: 512, baseCanvasHeight: 250, exportScale: 2.0 },
};

export function getTargetScalingInfo(target: TargetDevice): TargetScalingInfo {
  const isFeatureGraphic = target === 'google_play_feature_graphic';
  const isMac = target.startsWith('mac_');
  const isTablet = target.startsWith('ipad_') || target.startsWith('google_play_tablet_');
  const isDuoOuter = target.startsWith('iphone_duo_outer');
  const isDuoInner = target.startsWith('iphone_duo_inner');
  const isAppClip = target === 'app_clip_header';
  const isCreativePlacement = isCreativeAssetTarget(target);
  const targetDim = TARGET_DIMENSIONS[target] || TARGET_DIMENSIONS.iphone_6_9;
  const isLandscape = targetDim.width > targetDim.height;

  const scaling = TARGET_BASE_SCALING[target] || {
    baseCanvasWidth: isFeatureGraphic ? 512 : isMac ? 720 : isTablet ? 512 : 440,
    baseCanvasHeight: Math.round((isFeatureGraphic ? 512 : isMac ? 720 : isTablet ? 512 : 440) * (targetDim.height / targetDim.width)),
    exportScale: targetDim.width / (isFeatureGraphic ? 512 : isMac ? 720 : isTablet ? 512 : 440),
  };

  const physSafe = isCreativeAssetTarget(target) ? CREATIVE_SAFE_AREAS_PHYSICAL[target] : undefined;
  const safeArea = physSafe
    ? {
        left: physSafe.left / scaling.exportScale,
        top: physSafe.top / scaling.exportScale,
        width: physSafe.width / scaling.exportScale,
        height: physSafe.height / scaling.exportScale,
      }
    : undefined;

  return {
    baseCanvasWidth: scaling.baseCanvasWidth,
    baseCanvasHeight: scaling.baseCanvasHeight,
    exportScale: scaling.exportScale,
    physicalWidth: targetDim.width,
    physicalHeight: targetDim.height,
    isMac,
    isTablet,
    isFeatureGraphic,
    isLandscape,
    isDuoOuter,
    isDuoInner,
    isAppClip,
    isCreativePlacement,
    ...(safeArea ? { safeArea } : {}),
  };
}

export function targetPlatform(target: TargetDevice): 'IOS' | 'MAC_OS' | 'ANDROID' {
  if (target.startsWith('mac_')) return 'MAC_OS';
  if (target.startsWith('google_play_')) return 'ANDROID';
  return 'IOS';
}

export function publishingPlatformForTarget(config: CreativeConfig | null, target: TargetDevice): string | undefined {
  const entries = Object.keys(config?.publishing?.platforms || {});
  if (!entries.length) return undefined;
  const plat = targetPlatform(target);
  return entries.some(key => key.toUpperCase() === plat) ? plat : undefined;
}

export interface BackgroundConfig {
  type: 'solid' | 'gradient' | 'mesh' | 'image';
  colors?: string[];
  angle?: number;
  imageUrl?: string;
}

export interface ThemeConfig {
  stylePreset?: string;
  background: BackgroundConfig;
  fontFamily?: string;
  headlineColor?: string;
  subheadlineColor?: string;
  bezelStyle?: 'natural' | 'titanium_black' | 'titanium_natural' | 'silver' | 'midnight' | 'flat';
  shadow?: 'soft' | 'dramatic' | 'subtle' | 'none';
}

export interface CardOffset {
  x?: number;
  y?: number;
  scale?: number;
  rotate?: number;
  rotateX?: number;
  rotateY?: number;
}

export interface LocalizedCard {
  headline?: string;
  subheadline?: string;
  screenshot?: string;
  auxiliaryScreenshot?: string;
  badges?: string[];
  inheritDefault?: boolean;
}

export interface CardVariant {
  headline?: string;
  subheadline?: string;
  screenshot?: string;
  auxiliaryScreenshot?: string;
  badges?: string[];
  layout?: CardConfig['layout'];
  deviceOffset?: CardOffset;
  localizations?: Record<string, LocalizedCard>;
}

export interface CardConfig {
  id: string;
  headline: string;
  subheadline?: string;
  screenshot?: string;
  auxiliaryScreenshot?: string;
  badges?: string[];
  layout?:
    | 'mac_native_hero'
    | 'mac_native_left'
    | 'mac_native_right'
    | 'phone_bottom'
    | 'phone_center'
    | 'phone_tilt_left'
    | 'phone_tilt_right'
    | 'phone_bleed'
    | 'split_dual'
    | 'pure_text'
    | 'phone_floating_isometric'
    | 'phone_perspective_hero'
    | 'split_dual_perspective'
    | 'feature_graphic_banner'
    | 'landscape_hero'
    | 'landscape_left'
    | 'landscape_right'
    | 'app_clip_banner'
    | 'header_billboard'
    | 'search_showcase';
  deviceOffset?: CardOffset;
  customBackground?: BackgroundConfig;
  targets?: TargetDevice[];
  variants?: Partial<Record<TargetDevice, CardVariant>>;
}

export type ArchivePolicy =
  | { schema_version: 1; mediaMode: 'git' | 'lfs'; backend?: never }
  | { schema_version: 1; mediaMode: 'external'; backend: string };

export interface OpeningProposal {
  audience: string;
  benefit: string;
  cardIds: string[];
}

export interface PlatformPublishingConfig {
  appId?: string;
  version?: string;
  versionId?: string;
  uploadMethod?: 'screenshot-sets' | 'asset-library';
  targets?: TargetDevice[];
}

export interface PreviewTargetConfig {
  enabled?: boolean;
  source?: string;
  audioSource?: string;
  audio_source?: string;
  allowSilentAudio?: boolean;
  locales?: string[];
  posterFrameTimeCode?: string;
  posterRequired?: boolean;
  fps?: number;
  duration?: number;
  orientation?: 'portrait' | 'landscape';
  width?: number;
  height?: number;
  audio?: {
    required?: boolean;
    addSilentTrackIfMissing?: boolean;
  };
}

export interface LocalePreviewConfig extends PreviewTargetConfig {
  targets?: Partial<Record<TargetDevice, PreviewTargetConfig>>;
}

export interface CreativeConfig {
  archivePolicy?: ArchivePolicy;
  artifactPolicy?: { schema_version: 1; trialRetentionDays?: number; diagnosticRetentionDays?: number; quarantineDays?: number; mediaBudgetBytes?: number };
  storage?: { workspaceRoot?: string; objectRoot?: string; releaseRoot?: string; publicationRoot?: string };
  project: ProjectInfo;
  targets: TargetDevice[];
  theme: ThemeConfig;
  connectedTrack?: boolean;
  cards: CardConfig[];
  publishing?: {
    appId?: string;
    version?: string;
    versionId?: string;
    platform?: 'IOS' | 'MAC_OS' | 'TV_OS' | 'VISION_OS';
    uploadMethod?: 'screenshot-sets' | 'asset-library';
    platforms?: Partial<Record<'IOS' | 'MAC_OS', PlatformPublishingConfig>>;
  };
  previewVideo?: {
    locales?: string[];
    enabled: boolean;
    source?: string;
    audioSource?: string;
    audio_source?: string;
    allowSilentAudio?: boolean;
    posterFrameTimeCode?: string;
    posterRequired?: boolean;
    fps?: number;
    duration?: number;
    orientation?: 'portrait' | 'landscape';
    width?: number;
    height?: number;
    targets?: Partial<Record<TargetDevice, PreviewTargetConfig>>;
    audio?: {
      required?: boolean;
      addSilentTrackIfMissing?: boolean;
    };
  };
  previewStory?: unknown;
  localizations?: Record<string, Record<string, LocalizedCard | LocalePreviewConfig> & { previewVideo?: LocalePreviewConfig }>;
  studio?: { requireExportEvidence?: boolean; openings?: [OpeningProposal, OpeningProposal] };
}
