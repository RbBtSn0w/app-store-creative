import React, { useEffect, useRef, useState } from 'react';
import { defaultCardLayout } from '../project';
import { reviewCard } from '../layoutReview';
import { requireConfiguredFont } from '../fontReview';
import { CardConfig, CreativeCropPreview, TargetDevice, ThemeConfig, getCreativeCropBounds, getTargetScalingInfo, LocalizedCard } from '../types';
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
  cropPreview?: CreativeCropPreview;
  onReview?: (findings: string[]) => void;
  onUpdateText?: (field: 'headline' | 'subheadline', value: string) => void;
}

const CROP_PREVIEW_LABELS: Record<Exclude<CreativeCropPreview, 'none'>, string> = {
  iphone_portrait: 'iPhone Portrait Crop',
  iphone_landscape: 'iPhone Landscape Crop',
  ipad: 'iPad Crop',
};

export const CardView: React.FC<CardViewProps> = ({
  card,
  index,
  totalCards = 1,
  connected = false,
  target,
  theme,
  localizedText,
  isExport = false,
  cropPreview = 'none',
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
  const activeScreenshot = localizedText?.screenshot ?? card.screenshot;
  const activeAuxScreenshot = localizedText?.auxiliaryScreenshot ?? card.auxiliaryScreenshot;
  const activeBadges = (localizedText?.badges ?? card.badges ?? [])
    .filter((b): b is string => typeof b === 'string' && b.trim().length > 0)
    .slice(0, 3);
  const layout = card.layout || defaultCardLayout(target);
  const {
    baseCanvasWidth,
    baseCanvasHeight,
    exportScale,
    isMac,
    isLandscape,
    isAppClip,
    isCreativePlacement,
    safeArea,
  } = getTargetScalingInfo(target);
  const isNativeMac = target.startsWith('mac_') && layout.startsWith('mac_native_');
  const isNativeSide = isNativeMac && layout !== 'mac_native_hero';
  const isWatch = target.startsWith('watch_');
  const isLandscapeSide = isLandscape && !isMac && (layout === 'landscape_left' || layout === 'landscape_right');
  const isSideLayout = isNativeSide || isLandscapeSide;
  const isLandscapeHero = isLandscape && !isMac && !isSideLayout && !isAppClip && !isCreativePlacement;
  const isAppClipBanner = isAppClip || layout === 'app_clip_banner';
  const isCreativeLayout = isCreativePlacement && !!safeArea && (
    layout === 'header_billboard' || layout === 'search_showcase' || layout === 'pure_text'
  );
  const isLargeCreativeScale = isCreativePlacement && exportScale <= 2.1;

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
      case 'header_billboard':
      case 'search_showcase':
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

  const creativeCopyRegion = (
    <div
      data-copy-region
      className={
        layout === 'pure_text'
          ? 'relative z-20 text-center flex flex-col items-center justify-center max-w-[92%] mx-auto'
          : 'text-left flex flex-col justify-center pr-3'
      }
      style={
        layout !== 'pure_text' && safeArea
          ? {
              position: 'absolute',
              left: `${safeArea.left}px`,
              top: `${safeArea.top}px`,
              width: `${Math.round(safeArea.width * (isLargeCreativeScale ? 0.49 : 0.46))}px`,
              height: `${safeArea.height}px`,
              zIndex: 20,
            }
          : undefined
      }
    >
      <h2
        contentEditable={!isExport && !!onUpdateText}
        suppressContentEditableWarning
        onBlur={(e) => onUpdateText?.('headline', e.currentTarget.textContent || '')}
        className={`${isLargeCreativeScale ? 'text-[48px] font-black tracking-tight leading-[1.08] mb-3' : 'text-[30px] font-black tracking-tight leading-[1.10] mb-2'} drop-shadow-md outline-none focus:ring-1 focus:ring-blue-400 rounded px-1`}
        style={{
          color: resolvedTheme.headlineColor || '#FFFFFF',
          fontFamily: resolvedTheme.fontFamily,
          wordBreak: 'keep-all',
          overflowWrap: 'break-word',
          textWrap: 'balance',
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
          className={`${isLargeCreativeScale ? 'text-[20px] font-medium leading-[1.35]' : 'text-[13.5px] font-medium leading-[1.35]'} tracking-normal drop-shadow-sm outline-none focus:ring-1 focus:ring-blue-400 rounded px-1 ${
            !subheadline ? 'opacity-40 italic cursor-pointer' : ''
          }`}
          style={{
            color: resolvedTheme.subheadlineColor || 'rgba(255, 255, 255, 0.75)',
            fontFamily: resolvedTheme.fontFamily,
            wordBreak: 'keep-all',
            overflowWrap: 'break-word',
            textWrap: 'balance',
          }}
        >
          {subheadline || (!isExport && !!onUpdateText ? 'Add subheadline...' : '')}
        </p>
      )}
      {activeBadges.length > 0 && (
        <div
          className={`${isLargeCreativeScale ? 'mt-4 gap-2' : 'mt-2.5 gap-1.5'} flex flex-wrap ${
            layout === 'pure_text' ? 'justify-center' : 'justify-start'
          }`}
        >
          {activeBadges.map((badge, badgeIdx) => (
            <span
              key={`${badgeIdx}-${badge}`}
              data-creative-badge="true"
              className={`${
                isLargeCreativeScale
                  ? 'text-[13px] px-3 py-1'
                  : 'text-[10.5px] px-2.5 py-0.5'
              } font-semibold rounded-full bg-white/15 backdrop-blur-md border border-white/25 text-white whitespace-nowrap`}
              style={{ fontFamily: resolvedTheme.fontFamily }}
            >
              {badge}
            </span>
          ))}
        </div>
      )}
    </div>
  );

  const cropRect = !isExport && isCreativePlacement && cropPreview !== 'none'
    ? getCreativeCropBounds(target, cropPreview)
    : undefined;

  const cardContent = (
    <div
      ref={preview}
      data-card-id={card.id}
      data-card-index={index}
      data-creative-placement={isCreativePlacement ? target : undefined}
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
        {isCreativeLayout && layout !== 'pure_text' && bg.type !== 'solid' && bg.type !== 'image' && activeScreenshot && (
          <div data-creative-backdrop="ambient" className="absolute inset-0 overflow-hidden">
            <img
              src={activeScreenshot}
              alt=""
              aria-hidden="true"
              className="absolute inset-0 w-full h-full object-cover scale-105 blur-[24px] opacity-45 saturate-[1.3]"
            />
            <div
              className="absolute inset-0"
              style={{
                background: 'linear-gradient(90deg, rgba(6, 16, 20, 0.72) 0%, rgba(6, 16, 20, 0.56) 48%, rgba(6, 16, 20, 0.16) 100%)',
              }}
            />
          </div>
        )}
        {isCreativeLayout && bg.type === 'image' && bg.imageUrl && (
          <div
            data-creative-backdrop="image-scrim"
            className="absolute inset-0"
            style={{
              background: 'radial-gradient(ellipse 65% 70% at 50% 50%, rgba(7, 10, 20, 0.45) 0%, rgba(7, 10, 20, 0.12) 100%)',
            }}
          />
        )}
        {bg.type !== 'solid' && !isCreativeLayout && (
          <>
            <div className="absolute -top-24 -left-24 w-72 h-72 bg-indigo-500/20 rounded-full blur-3xl" />
            <div className="absolute -bottom-24 -right-24 w-80 h-80 bg-purple-500/20 rounded-full blur-3xl" />
          </>
        )}
      </div>

      {isCreativeLayout && layout !== 'pure_text' && activeAuxScreenshot && safeArea && safeArea.left >= 160 && (
        <div
          data-auxiliary-art="true"
          className="pointer-events-none absolute z-10 flex items-center justify-start"
          style={{
            left: `${-Math.round(safeArea.left * 0.16)}px`,
            top: '50%',
            width: `${Math.round(safeArea.left * 0.96)}px`,
            maxHeight: `${Math.round(baseCanvasHeight * 0.62)}px`,
            transform: 'translateY(-50%) rotate(-6deg)',
          }}
        >
          <img
            src={activeAuxScreenshot}
            alt=""
            aria-hidden="true"
            className="w-full h-auto max-h-full object-contain rounded-2xl opacity-40 ring-1 ring-white/15 shadow-2xl"
          />
        </div>
      )}

      {cropRect && cropPreview !== 'none' && (
        <div data-crop-preview={cropPreview} className="pointer-events-none absolute inset-0 z-[25]">
          {cropRect.top > 0 && (
            <div className="absolute left-0 right-0 top-0 bg-black/55" style={{ height: `${cropRect.top}px` }} />
          )}
          {cropRect.top + cropRect.height < baseCanvasHeight && (
            <div
              className="absolute left-0 right-0 bg-black/55"
              style={{
                top: `${cropRect.top + cropRect.height}px`,
                height: `${baseCanvasHeight - (cropRect.top + cropRect.height)}px`,
              }}
            />
          )}
          {cropRect.left > 0 && (
            <div
              className="absolute bg-black/55"
              style={{ left: 0, top: `${cropRect.top}px`, width: `${cropRect.left}px`, height: `${cropRect.height}px` }}
            />
          )}
          {cropRect.left + cropRect.width < baseCanvasWidth && (
            <div
              className="absolute bg-black/55"
              style={{
                left: `${cropRect.left + cropRect.width}px`,
                top: `${cropRect.top}px`,
                width: `${baseCanvasWidth - (cropRect.left + cropRect.width)}px`,
                height: `${cropRect.height}px`,
              }}
            />
          )}
          <div
            className="absolute border-2 border-dashed border-amber-300/80 rounded-xl"
            style={{
              left: `${cropRect.left}px`,
              top: `${cropRect.top}px`,
              width: `${cropRect.width}px`,
              height: `${cropRect.height}px`,
            }}
          >
            <span className="absolute bottom-2 right-2 text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded bg-amber-950/90 text-amber-200 border border-amber-400/40 whitespace-nowrap">
              {CROP_PREVIEW_LABELS[cropPreview]}
            </span>
          </div>
        </div>
      )}

      {safeArea && (
        <div
          data-safe-area="true"
          className={`pointer-events-none absolute z-30 ${
            isExport ? 'opacity-0' : 'border border-dashed border-cyan-300/60 rounded-xl'
          }`}
          style={{
            left: `${safeArea.left}px`,
            top: `${safeArea.top}px`,
            width: `${safeArea.width}px`,
            height: `${safeArea.height}px`,
          }}
        >
          {!isExport && (
            <span className="absolute -top-5 left-0 text-[10px] font-mono uppercase tracking-wider px-2 py-0.5 rounded bg-cyan-950/90 text-cyan-200 border border-cyan-400/40 whitespace-nowrap">
              Art Safe Area · All Orientations
            </span>
          )}
        </div>
      )}

      {isCreativeLayout && safeArea ? (
        layout === 'pure_text' ? (
          <div
            className="absolute z-20 flex flex-col items-center justify-center px-6"
            style={{
              left: `${safeArea.left}px`,
              top: `${safeArea.top}px`,
              width: `${safeArea.width}px`,
              height: `${safeArea.height}px`,
            }}
          >
            {creativeCopyRegion}
          </div>
        ) : (() => {
          const copyWidth = Math.round(safeArea.width * (isLargeCreativeScale ? 0.49 : 0.46));
          const gap = isLargeCreativeScale ? 24 : 14;
          const deviceLeft = safeArea.left + copyWidth + gap;
          const rightPad = isLargeCreativeScale ? 44 : 24;
          const deviceBoxW = Math.max(Math.round(safeArea.width * 0.48), baseCanvasWidth - deviceLeft - rightPad);
          const verticalPad = target === 'ios_header_search_universal'
            ? Math.max(72, Math.round(safeArea.top - 160))
            : isLargeCreativeScale ? 44 : 36;
          const deviceTop = verticalPad;
          const deviceBoxH = target === 'ios_header_search_universal'
            ? Math.min(baseCanvasHeight - 144, Math.round(safeArea.height + 340))
            : baseCanvasHeight - verticalPad * 2;
          return (
            <>
              {creativeCopyRegion}
              <div
                data-device-region
                className="absolute z-20 flex items-center justify-center"
                style={{
                  left: `${deviceLeft}px`,
                  top: `${deviceTop}px`,
                  width: `${deviceBoxW}px`,
                  height: `${deviceBoxH}px`,
                }}
              >
                <DeviceFrame
                  nativeWindow={false}
                  maxWidth={deviceBoxW}
                  maxHeight={deviceBoxH}
                  screenshot={activeScreenshot}
                  offset={computedOffset}
                  theme={resolvedTheme}
                  target={target}
                />
              </div>
            </>
          );
        })()
      ) : (
        <>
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
        </>
      )}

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
