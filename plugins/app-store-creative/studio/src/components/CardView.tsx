import React, { useEffect, useRef, useState } from 'react';
import { defaultCardLayout } from '../project';
import { reviewCard } from '../layoutReview';
import { requireConfiguredFont } from '../fontReview';
import { CardConfig, TargetDevice, ThemeConfig, getTargetScalingInfo, LocalizedCard } from '../types';
import { DeviceFrame } from './DeviceFrame';
import { STYLE_PRESETS, StylePresetId } from '../stylePresets';

interface CardViewProps {
  card: CardConfig;
  index: number;
  totalCards?: number;
  target: TargetDevice;
  theme: ThemeConfig;
  locale?: string;
  localizedText?: LocalizedCard;
  isExport?: boolean;
  connected?: boolean;
  onReview?: (findings: string[]) => void;
  onUpdateText?: (field: 'headline' | 'subheadline', value: string) => void;
}

export const CardView: React.FC<CardViewProps> = ({
  card,
  index,
  totalCards = 1,
  connected = false,
  target,
  theme,
  localizedText,
  isExport = false,
  onUpdateText,
  onReview,
}) => {
  const preview = useRef<HTMLDivElement>(null);
  const reviewCallback = useRef(onReview); reviewCallback.current = onReview;
  const [findings, setFindings] = useState<string[]>([]);
  useEffect(() => {
    if (isExport || !preview.current) return;
    let active = true;
    const element = preview.current;
    let fontIssue = '';
    const review = () => { if (active) { const next = [...reviewCard(element), ...(fontIssue ? [fontIssue] : [])]; setFindings(next); reviewCallback.current?.(next); } };
    const observer = new ResizeObserver(review);
    observer.observe(element);
    for (const text of element.querySelectorAll('h2, p')) observer.observe(text);
    element.addEventListener('load', review, true);
    void document.fonts.ready.then(() => requireConfiguredFont(theme.fontFamily)).catch(reason => { fontIssue = reason.message; }).then(review);
    review();
    return () => { active = false; observer.disconnect(); element.removeEventListener('load', review, true); };
  }, [card, theme, target, localizedText, isExport]);
  const headline = localizedText?.headline ?? card.headline;
  const subheadline = localizedText?.subheadline ?? card.subheadline;
  const layout = card.layout || defaultCardLayout(target);
  const {
    baseCanvasWidth,
    baseCanvasHeight,
    isMac,
    isLandscape,
    isAppClip,
  } = getTargetScalingInfo(target);
  const isNativeMac = target.startsWith('mac_') && layout.startsWith('mac_native_');
  const isNativeSide = isNativeMac && layout !== 'mac_native_hero';
  const isWatch = target.startsWith('watch_');
  const isLandscapeSide = isLandscape && !isMac && (layout === 'landscape_left' || layout === 'landscape_right');
  const isSideLayout = isNativeSide || isLandscapeSide;
  const isLandscapeHero = isLandscape && !isMac && !isSideLayout && !isAppClip;
  const isAppClipBanner = isAppClip || layout === 'app_clip_banner';

  // Resolve theme with style preset if specified
  const preset = theme.stylePreset && (theme.stylePreset in STYLE_PRESETS)
    ? STYLE_PRESETS[theme.stylePreset as StylePresetId]
    : undefined;

  const rawPresetBg = preset?.theme.background;
  const mergedBg = rawPresetBg
    ? {
        ...rawPresetBg,
        ...(theme.background || {}),
        colors: theme.background?.colors?.length ? theme.background.colors : rawPresetBg.colors,
        angle: theme.background?.angle ?? rawPresetBg.angle,
      }
    : (theme.background || { type: 'gradient', colors: ['#0A0E1A', '#311042'] });

  const resolvedTheme: ThemeConfig = {
    ...theme,
    headlineColor: preset?.theme.headlineColor || theme.headlineColor || '#FFFFFF',
    subheadlineColor: preset?.theme.subheadlineColor || theme.subheadlineColor || 'rgba(255, 255, 255, 0.75)',
    bezelStyle: preset?.theme.bezelStyle || theme.bezelStyle || 'natural',
    shadow: preset?.theme.shadow || theme.shadow || 'dramatic',
    background: card.customBackground || mergedBg,
  };

  // Compute background style
  const bg = card.customBackground || resolvedTheme.background;
  const getBackgroundStyle = () => {
    if (bg.type === 'image' && bg.imageUrl) {
      return { backgroundImage: `url(${JSON.stringify(bg.imageUrl)})`, backgroundSize: 'cover', backgroundPosition: 'center' };
    }
    if (bg.type === 'solid'  && bg.colors?.[0]) {
      return { backgroundColor: bg.colors[0] };
    }
    if (bg.type === 'gradient' && bg.colors && bg.colors.length >= 2) {
      const angle = bg.angle ?? 135;
      return {
        backgroundImage: `linear-gradient(${angle}deg, ${bg.colors.join(', ')})`,
      };
    }
    return {
      backgroundImage: 'linear-gradient(135deg, #0A0E1A 0%, #1E1B4B 50%, #311042 100%)',
    };
  };

  const isFeatureGraphic = target === 'google_play_feature_graphic' || layout === 'feature_graphic_banner';

  const getLayoutClasses = () => {
    if (isFeatureGraphic) {
      return 'flex-row items-center justify-between px-10 py-6';
    }
    switch (layout) {
      case 'mac_native_left':
        return target.startsWith('mac_') ? 'flex-row items-center justify-between px-8 gap-8' : 'justify-between items-center';
      case 'mac_native_right':
        return target.startsWith('mac_') ? 'flex-row-reverse items-center justify-between px-8 gap-8' : 'justify-between items-center';
      case 'landscape_left':
        return isLandscape && !isMac ? 'flex-row items-center justify-between px-8 gap-6' : 'justify-between items-center';
      case 'landscape_right':
        return isLandscape && !isMac ? 'flex-row-reverse items-center justify-between px-8 gap-6' : 'justify-between items-center';
      case 'app_clip_banner':
      case 'landscape_hero':
        return 'justify-between items-center';
      case 'phone_center':
        return 'justify-center items-center py-8';
      case 'phone_bleed':
        return 'justify-between items-center pb-0';
      case 'phone_floating_isometric':
      case 'phone_perspective_hero':
      case 'split_dual_perspective':
      case 'phone_tilt_left':
      case 'phone_tilt_right':
      case 'phone_bottom':
      default:
        return 'justify-between items-center';
    }
  };

  // Calculate layout-specific default 3D offsets if not explicitly set
  const computedOffset = {
    x: card.deviceOffset?.x ?? 0,
    y: card.deviceOffset?.y ?? ((isMac || isWatch || isLandscape || isAppClipBanner) ? 0 : layout === 'phone_floating_isometric' ? 40 : 25),
    scale: card.deviceOffset?.scale ?? (layout === 'phone_perspective_hero' ? 1.08 : 1),
    rotate: card.deviceOffset?.rotate ?? (layout === 'phone_floating_isometric' ? -6 : 0),
    rotateX: card.deviceOffset?.rotateX ?? (layout === 'phone_floating_isometric' ? 14 : layout === 'phone_perspective_hero' ? 18 : 0),
    rotateY: card.deviceOffset?.rotateY ?? (layout === 'phone_floating_isometric' ? -12 : 0),
  };

  // Only shared backgrounds span the deck; explicit per-card backgrounds stay local.
  const trackLength = Number.isFinite(totalCards) ? Math.max(1, Math.floor(totalCards)) : 1;
  const useConnectedBackground = connected && !card.customBackground && trackLength > 1;
  const backgroundIndex = Math.min(Math.max(0, index), trackLength - 1);

  const cardContent = (
    <div
      ref={preview}
      data-card-id={card.id}
      data-card-index={index}
      className={`relative flex ${isFeatureGraphic ? 'flex-row items-center justify-between p-8' : isSideLayout ? '' : 'flex-col'} overflow-hidden text-center select-none shadow-2xl transition-all duration-300 ${
        isExport ? '' : 'rounded-[32px] ring-1 ring-white/10'
      } ${getLayoutClasses()}`}
      style={{
        width: `${baseCanvasWidth}px`,
        height: `${baseCanvasHeight}px`,
      }}
    >
      <div
        data-background-track={useConnectedBackground ? 'connected' : 'isolated'}
        className="pointer-events-none absolute top-0"
        style={{
          width: `${baseCanvasWidth * (useConnectedBackground ? trackLength : 1)}px`,
          height: `${baseCanvasHeight}px`,
          left: `${useConnectedBackground ? -backgroundIndex * baseCanvasWidth : 0}px`,
          ...getBackgroundStyle(),
        }}
      >
        {/* Keep decoration in the shared coordinate space to avoid repeated seams. */}
        {bg.type !== 'solid' && <>
          <div className="absolute -top-24 -left-24 w-72 h-72 bg-indigo-500/20 rounded-full blur-3xl" />
          <div className="absolute -bottom-24 -right-24 w-80 h-80 bg-purple-500/20 rounded-full blur-3xl" />
        </>}
      </div>

      {/* Top Marketing Copy Section */}
      <div data-copy-region className={`relative z-20 ${isSideLayout ? 'text-left w-[240px] shrink-0' : isFeatureGraphic ? 'text-left max-w-[50%] px-4' : isWatch ? 'pt-2 px-3 pb-1 max-w-[95%] mx-auto flex flex-col items-center' : (isMac || isLandscapeHero || isAppClipBanner) ? 'pt-5 px-6 pb-2 max-w-[90%] mx-auto flex flex-col items-center' : 'pt-12 px-6 pb-4 max-w-[90%] mx-auto flex flex-col items-center'}`}>
        <h2
          contentEditable={!isExport && !!onUpdateText}
          suppressContentEditableWarning
          onBlur={(e) => onUpdateText?.('headline', e.currentTarget.textContent || '')}
          className={`${isWatch ? 'text-sm font-extrabold tracking-tight leading-tight mb-0.5' : (isMac || isLandscapeHero || isAppClipBanner) ? 'text-2xl font-extrabold tracking-tight leading-tight mb-1' : 'text-3xl font-extrabold tracking-tight leading-tight mb-2'} drop-shadow-md outline-none focus:ring-1 focus:ring-blue-400 rounded px-1`}
          style={{
            color: resolvedTheme.headlineColor || '#FFFFFF',
            fontFamily: resolvedTheme.fontFamily,
            overflowWrap: 'anywhere',
          }}
        >
          {headline}
        </h2>
        {(subheadline || (!isExport && !!onUpdateText)) && (
          <p
            contentEditable={!isExport && !!onUpdateText}
            suppressContentEditableWarning
            onFocus={(e) => {
              if (!subheadline && e.currentTarget.textContent === 'Add subheadline...') {
                e.currentTarget.textContent = '';
              }
            }}
            onBlur={(e) => {
              const val = e.currentTarget.textContent?.trim() || '';
              if (!val && !isExport && !!onUpdateText) {
                e.currentTarget.textContent = 'Add subheadline...';
                onUpdateText?.('subheadline', '');
              } else {
                onUpdateText?.('subheadline', val);
              }
            }}
            className={`${isWatch ? 'text-[10px] font-medium' : (isMac || isLandscapeHero || isAppClipBanner) ? 'text-xs font-medium' : 'text-sm font-medium'} tracking-normal leading-snug drop-shadow-sm outline-none focus:ring-1 focus:ring-blue-400 rounded px-1 ${
              !subheadline ? 'opacity-40 italic cursor-pointer' : ''
            } ${
              isFeatureGraphic ? 'max-w-[320px]' : isWatch ? 'max-w-[180px]' : (isMac || isLandscape) ? 'max-w-[480px]' : 'max-w-[280px]'
            }`}
            style={{
              color: resolvedTheme.subheadlineColor || 'rgba(255, 255, 255, 0.75)',
              fontFamily: resolvedTheme.fontFamily,
              overflowWrap: 'anywhere',
            }}
          >
            {subheadline || (!isExport && !!onUpdateText ? 'Add subheadline...' : '')}
          </p>
        )}
      </div>

      {/* Device Frame Display Area */}
      {layout !== 'pure_text' && <div data-device-region className={`relative z-10 ${isSideLayout ? 'flex-1 h-full min-w-0 flex items-center justify-center' : isFeatureGraphic ? 'flex-1 h-full flex items-center justify-center' : (isMac || isWatch || isLandscapeHero || isAppClipBanner) ? 'flex-1 w-full min-h-0 flex items-center justify-center pb-2' : 'flex-1 w-full flex items-end justify-center overflow-visible pb-0'}`}>
        <DeviceFrame
          nativeWindow={isNativeMac}
          maxWidth={isSideLayout ? (isMac ? 380 : Math.max(280, baseCanvasWidth - 336)) : isWatch ? 180 : isAppClipBanner ? 390 : 610}
          maxHeight={isSideLayout ? 360 : isWatch ? 180 : isAppClipBanner ? 260 : 340}
          screenshot={localizedText?.screenshot ?? card.screenshot}
          offset={computedOffset}
          theme={resolvedTheme}
          target={target}
          className={
            (isMac || isWatch || isLandscape || isAppClipBanner)
              ? ''
              : isFeatureGraphic
              ? 'scale-75 -translate-y-4'
              : layout === 'phone_bleed'
              ? 'scale-110 translate-y-12'
              : 'translate-y-6'
          }
        />
      </div>}

      {/* Visual metadata badge */}
      {!isExport && (
        <div className="absolute bottom-2 left-3 z-30 pointer-events-none">
          <span className="text-[10px] uppercase font-mono tracking-wider px-2 py-0.5 rounded-full bg-black/40 text-white/60 backdrop-blur-sm border border-white/5">
            {card.id}
          </span>
        </div>
      )}
    </div>
  );

  if (isExport) {
    return (
      <div
        className="w-full h-full overflow-hidden flex items-center justify-center"
        style={{
          width: `${baseCanvasWidth}px`,
          height: `${baseCanvasHeight}px`,
        }}
      >
        {cardContent}
      </div>
    );
  }

  return <>{cardContent}{findings.length > 0 && <p role="alert" className="text-sm text-amber-200 mt-3 max-w-sm">
    {findings.join('. ')}
  </p>}</>;
};
