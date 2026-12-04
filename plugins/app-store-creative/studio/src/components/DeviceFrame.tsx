import React from 'react';
import { CardOffset, TargetDevice, ThemeConfig } from '../types';

interface DeviceFrameProps {
  screenshot?: string;
  offset?: CardOffset;
  theme?: ThemeConfig;
  target?: TargetDevice;
  className?: string;
  nativeWindow?: boolean;
  maxWidth?: number;
  maxHeight?: number;
}

export const DeviceFrame: React.FC<DeviceFrameProps> = ({
  screenshot,
  offset = {},
  theme,
  target = 'iphone_6_9',
  className = '',
  nativeWindow = false,
  maxWidth = 640,
  maxHeight = 400,
}) => {
  const { x = 0, y = 0, scale = 1, rotate = 0, rotateX = 0, rotateY = 0 } = offset;
  const shadowStyle = theme?.shadow || 'dramatic';
  const bezelStyle = theme?.bezelStyle || 'natural';

  const transform3d = `perspective(1200px) translate3d(${x}px, ${y}px, 0) scale(${scale}) rotate(${rotate}deg) rotateX(${rotateX}deg) rotateY(${rotateY}deg)`;

  // Shadow classes
  const getShadow = () => {
    switch (shadowStyle) {
      case 'dramatic':
        return 'drop-shadow-[0_35px_60px_rgba(0,0,0,0.65)] drop-shadow-[0_15px_25px_rgba(0,0,0,0.4)]';
      case 'soft':
        return 'drop-shadow-[0_20px_40px_rgba(0,0,0,0.35)]';
      case 'subtle':
        return 'drop-shadow-[0_10px_20px_rgba(0,0,0,0.2)]';
      case 'none':
      default:
        return '';
    }
  };

  // Bezel border styles
  const getBezelGradient = () => {
    switch (bezelStyle) {
      case 'titanium_black':
        return 'bg-gradient-to-b from-[#3A393E] via-[#1E1E22] to-[#2B2A2E] ring-1 ring-[#525157]/40';
      case 'titanium_natural':
        return 'bg-gradient-to-b from-[#8C867E] via-[#635D56] to-[#7A746C] ring-1 ring-[#A59F97]/50';
      case 'silver':
        return 'bg-gradient-to-b from-[#E2E2E6] via-[#B9B9C0] to-[#D5D5DB] ring-1 ring-white/60';
      case 'midnight':
        return 'bg-gradient-to-b from-[#1C2333] via-[#0E131F] to-[#161D2B] ring-1 ring-[#323D57]/40';
      case 'flat':
        return 'bg-[#1A1A1A] ring-1 ring-black';
      case 'natural':
      default:
        return 'bg-gradient-to-b from-[#4A4A4E] via-[#2A2A2E] to-[#3A3A3E] ring-1 ring-white/20';
    }
  };

  const isTablet = target.startsWith('ipad_') || target.startsWith('google_play_tablet_');
  const isMac = target.startsWith('mac_');
  const isWatch = target.startsWith('watch_');
  const isAndroidPhone = target === 'google_play_phone';
  const isAppClip = target === 'app_clip_header';
  const isCreativeHeader = target === 'ios_product_page_header';
  const isCreativeSearch = target === 'ios_search_results';
  const isCreativeUniversal = target === 'ios_header_search_universal';
  const isDuoInner = target.startsWith('iphone_duo_inner');
  const isDuoOuter = target.startsWith('iphone_duo_outer');
  const isPhone55 = target === 'iphone_5_5' || target === 'iphone_5_5_landscape';
  const isLandscape = target.endsWith('_landscape');

  // Constrain wide landscape bezels (e.g., side-by-side iPad or Duo Outer cards) to avoid copy overlap.
  const fitLandscapeFrame = (w: number, h: number): React.CSSProperties | undefined => {
    if (!isLandscape) return undefined;
    const scaleFactor = Math.min(1, maxWidth / w, maxHeight / h);
    if (scaleFactor >= 1) return undefined;
    return {
      width: `${Math.round(w * scaleFactor)}px`,
      height: `${Math.round(h * scaleFactor)}px`,
    };
  };

  if (isAppClip) {
    const clipW = Math.min(maxWidth, Math.round(maxHeight * 1.5));
    const clipH = Math.round(clipW / 1.5);
    return (
      <div data-device-frame data-device-family="app_clip"
        className={`relative select-none ${getShadow()} ${className}`}
        style={{
          transform: transform3d,
          transformOrigin: 'center center',
          transformStyle: 'preserve-3d',
        }}
      >
        <div
          className="relative aspect-[3/2] rounded-[18px] overflow-hidden ring-1 ring-white/15 bg-[#0D1117]"
          style={{ width: `${clipW}px`, height: `${clipH}px` }}
        >
          {screenshot ? (
            <img src={screenshot} alt="App Clip Header" className="block w-full h-full object-contain object-center" />
          ) : (
            <div className="w-full h-full bg-gradient-to-br from-indigo-500/25 via-slate-900 to-purple-500/25 p-6 flex flex-col justify-between text-white">
              <div className="h-4 w-28 bg-white/25 rounded" />
              <div className="h-16 bg-white/10 border border-white/15 rounded-xl" />
            </div>
          )}
        </div>
      </div>
    );
  }

  if (isCreativeHeader || isCreativeSearch || isCreativeUniversal) {
    const family = isCreativeHeader
      ? 'creative_header'
      : isCreativeSearch
      ? 'creative_search'
      : 'creative_universal';
    const ratio = isCreativeHeader ? 3840 / 1646 : isCreativeSearch ? 1.5 : 5244 / 2950;
    const frameW = Math.min(maxWidth, Math.round(maxHeight * ratio));
    const frameH = Math.round(frameW / ratio);
    return (
      <div data-device-frame data-device-family={family}
        className={`relative select-none ${getShadow()} ${className}`}
        style={{
          transform: transform3d,
          transformOrigin: 'center center',
          transformStyle: 'preserve-3d',
        }}
      >
        {screenshot ? (
          <img
            src={screenshot}
            alt="App Store Creative Showcase"
            className="block object-contain rounded-[18px] ring-1 ring-white/20"
            style={{ width: 'auto', height: 'auto', maxWidth, maxHeight }}
          />
        ) : (
          <div
            className="relative rounded-[20px] overflow-hidden ring-1 ring-white/15 bg-[#0B0F19]"
            style={{ width: `${frameW}px`, height: `${frameH}px` }}
          >
            <div className="w-full h-full bg-gradient-to-br from-cyan-500/20 via-slate-900 to-indigo-500/25 p-5 flex flex-col justify-between text-white">
              <div className="h-3.5 w-24 bg-white/25 rounded" />
              <div className="h-14 bg-white/10 border border-white/15 rounded-xl" />
            </div>
          </div>
        )}
      </div>
    );
  }

  if (isWatch) {
    return (
      <div data-device-frame data-device-family="watch_ultra"
        className={`relative transition-transform duration-200 select-none ${getShadow()} ${className}`}
        style={{
          transform: transform3d,
          transformOrigin: 'center center',
          transformStyle: 'preserve-3d',
        }}
      >
        <div className={`relative w-[136px] h-[162px] rounded-[30px] p-[3px] ${getBezelGradient()} shadow-inner`}>
          <div className="absolute top-[38px] -right-[3px] w-[3px] h-[22px] bg-[#3A3A3E] rounded-r-sm" />
          <div className="absolute top-[74px] -right-[3px] w-[3px] h-[28px] bg-[#2E2E32] rounded-r-sm" />
          <div className="relative w-full h-full bg-[#0B0B0D] rounded-[27px] p-[5px] ring-1 ring-black/80">
            <div className="relative w-full h-full bg-black rounded-[22px] overflow-hidden shadow-inner ring-1 ring-white/10">
              {screenshot ? (
                <img src={screenshot} alt="Apple Watch Ultra Screenshot" className="w-full h-full object-contain object-center" crossOrigin="anonymous" />
              ) : (
                <div className="w-full h-full bg-[#090D16] text-white p-3 flex flex-col justify-between font-sans">
                  <div className="h-3 w-12 bg-white/25 rounded" />
                  <div className="h-12 bg-indigo-500/20 border border-white/10 rounded-lg" />
                </div>
              )}
              <div className="pointer-events-none absolute inset-0 bg-gradient-to-tr from-transparent via-white/[0.04] to-transparent" />
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (isMac && nativeWindow && screenshot) {
    return (
      <div data-device-frame data-native-window="true"
        className={`relative select-none ${getShadow()} ${className}`}
        style={{ transform: transform3d, transformOrigin: 'center center', transformStyle: 'preserve-3d' }}>
        <img src={screenshot} alt="Mac App Screenshot" className="block object-contain"
          style={{ width: 'auto', height: 'auto', maxWidth, maxHeight }} />
      </div>
    );
  }

  // RENDER MAC FRAME
  if (isMac) {
    return (
      <div data-device-frame
        className={`relative transition-transform duration-200 select-none ${getShadow()} ${className}`}
        style={{
          transform: transform3d,
          transformOrigin: 'center center',
          transformStyle: 'preserve-3d',
        }}
      >
        <div className={`relative w-[480px] h-[260px] rounded-[16px] p-[8px] ${getBezelGradient()}`}>
          <div className="relative w-full h-full bg-[#121214] rounded-[10px] overflow-hidden shadow-inner flex flex-col">
            {/* Preserve the captured window's native chrome and complete content. */}
            {screenshot ? (
              <img src={screenshot} alt="Mac App Screenshot" className="w-full h-full object-contain" />
            ) : (
              <div className="flex-1 bg-[#0D1117] p-3 text-white flex flex-col justify-between">
                <div className="h-4 w-28 bg-white/20 rounded" />
                <div className="h-16 bg-white/5 border border-white/10 rounded-lg p-2" />
              </div>
            )}
          </div>
        </div>
      </div>
    );
  }

  // RENDER IPHONE DUO INNER (7.6" foldable canvas with center fold line, under-display camera)
  if (isDuoInner) {
    return (
      <div data-device-frame data-device-family="iphone_duo_inner"
        className={`relative transition-transform duration-200 select-none ${getShadow()} ${className}`}
        style={{
          transform: transform3d,
          transformOrigin: 'center center',
          transformStyle: 'preserve-3d',
        }}
      >
        <div
          className={`relative ${isLandscape ? 'w-[560px] h-[400px]' : 'w-[420px] h-[588px]'} rounded-[32px] p-[3px] ${getBezelGradient()} shadow-inner`}
          style={isLandscape ? fitLandscapeFrame(560, 400) : undefined}
        >
          <div className="relative w-full h-full bg-[#0B0B0D] rounded-[29px] p-[7px] ring-1 ring-black/80">
            <div className="relative w-full h-full bg-black rounded-[20px] overflow-hidden shadow-inner ring-1 ring-white/10">
              {screenshot ? (
                <img src={screenshot} alt="iPhone Duo Inner Screenshot" className="w-full h-full object-contain object-center" />
              ) : (
                <div className="w-full h-full bg-[#090D16] text-white p-5 flex flex-col justify-between">
                  <div className="h-5 w-32 bg-white/20 rounded-md" />
                  <div className="grid grid-cols-2 gap-3 flex-1 my-4">
                    <div className="bg-white/5 border border-white/10 rounded-xl" />
                    <div className="bg-indigo-500/15 border border-white/10 rounded-xl" />
                  </div>
                  <div className="w-28 h-1 bg-white/30 rounded-full mx-auto" />
                </div>
              )}
              {/* Subtle center fold hinge indicator on mockups only */}
              {!screenshot && (
                <div className={`pointer-events-none absolute ${isLandscape ? 'inset-y-0 left-1/2 -translate-x-1/2 w-[2px] bg-gradient-to-b' : 'inset-x-0 top-1/2 -translate-y-1/2 h-[2px] bg-gradient-to-r'} from-transparent via-white/15 to-transparent z-20`} />
              )}
              <div className="pointer-events-none absolute inset-0 bg-gradient-to-tr from-transparent via-white/[0.04] to-transparent" />
            </div>
          </div>
        </div>
      </div>
    );
  }

  // RENDER IPHONE DUO OUTER (5.4" cover display with hinge spine and distinct black display bezel)
  if (isDuoOuter) {
    return (
      <div data-device-frame data-device-family="iphone_duo_outer"
        className={`relative transition-transform duration-200 select-none ${getShadow()} ${className}`}
        style={{
          transform: transform3d,
          transformOrigin: 'center center',
          transformStyle: 'preserve-3d',
        }}
      >
        <div
          className={`relative ${isLandscape ? 'w-[468px] h-[328px]' : 'w-[328px] h-[468px]'} rounded-[36px] p-[3px] ${getBezelGradient()} shadow-inner`}
          style={isLandscape ? fitLandscapeFrame(468, 328) : undefined}
        >
          {/* Hinge spine accent */}
          <div className={`absolute ${isLandscape ? 'top-0 inset-x-10 h-[3px]' : 'left-0 inset-y-10 w-[3px]'} bg-white/25 rounded-full z-20`} />
          <div className="relative w-full h-full bg-[#0B0B0D] rounded-[33px] p-[7px] ring-1 ring-black/80">
            <div className="relative w-full h-full bg-black rounded-[22px] overflow-hidden shadow-inner ring-1 ring-white/10">
              {/* Corner camera on mockups only so real screenshots keep their corner/status UI intact */}
              {!screenshot && (
                <div className="absolute top-[12px] right-[14px] w-3 h-3 bg-black rounded-full z-30 ring-1 ring-[#2A2A2E] flex items-center justify-center">
                  <div className="w-1.5 h-1.5 rounded-full bg-[#111827]" />
                </div>
              )}
              {screenshot ? (
                <img src={screenshot} alt="iPhone Duo Outer Screenshot" className="w-full h-full object-contain object-center" />
              ) : (
                <div className="w-full h-full bg-[#090D16] text-white p-4 pt-8 flex flex-col justify-between">
                  <div className="h-4 w-24 bg-white/20 rounded-md" />
                  <div className="h-24 bg-gradient-to-br from-indigo-500/20 to-purple-500/20 border border-white/10 rounded-xl" />
                  <div className="w-20 h-1 bg-white/30 rounded-full mx-auto" />
                </div>
              )}
              <div className="pointer-events-none absolute inset-0 bg-gradient-to-tr from-transparent via-white/[0.04] to-transparent" />
            </div>
          </div>
        </div>
      </div>
    );
  }

  // RENDER IPAD / TABLET FRAME
  if (isTablet) {
    if (isLandscape) {
      return (
        <div data-device-frame data-device-family="ipad_landscape"
          className={`relative transition-transform duration-200 select-none ${getShadow()} ${className}`}
          style={{
            transform: transform3d,
            transformOrigin: 'center center',
            transformStyle: 'preserve-3d',
          }}
        >
          <div
            className={`relative w-[460px] h-[350px] rounded-[28px] p-[3px] ${getBezelGradient()} shadow-inner`}
            style={fitLandscapeFrame(460, 350)}
          >
            <div className="relative w-full h-full bg-[#0B0B0D] rounded-[25px] p-[7px] ring-1 ring-black/80">
              <div className="absolute top-[2px] left-1/2 -translate-x-1/2 w-[4px] h-[4px] rounded-full bg-[#1E222B] ring-1 ring-white/15 z-20" />
              <div className="relative w-full h-full bg-black rounded-[12px] overflow-hidden shadow-inner ring-1 ring-white/10">
                {screenshot ? (
                  <img src={screenshot} alt="Landscape Tablet Screenshot" className="w-full h-full object-contain object-center" />
                ) : (
                  <div className="w-full h-full bg-[#090D16] text-white p-5 flex flex-col justify-between">
                    <div className="h-5 w-32 bg-white/20 rounded-md" />
                    <div className="h-32 bg-gradient-to-br from-indigo-500/20 to-purple-500/20 border border-white/10 rounded-xl p-3" />
                    <div className="w-24 h-1 bg-white/30 rounded-full mx-auto" />
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      );
    }
    return (
      <div data-device-frame
        className={`relative transition-transform duration-200 select-none ${getShadow()} ${className}`}
        style={{
          transform: transform3d,
          transformOrigin: 'center center',
          transformStyle: 'preserve-3d',
        }}
      >
        <div className={`relative w-[350px] h-[460px] rounded-[28px] p-[3px] ${getBezelGradient()} shadow-inner`}>
          <div className="relative w-full h-full bg-[#0B0B0D] rounded-[25px] p-[7px] ring-1 ring-black/80">
            <div className="absolute top-[2px] left-1/2 -translate-x-1/2 w-[4px] h-[4px] rounded-full bg-[#1E222B] ring-1 ring-white/15 z-20" />
            <div className="relative w-full h-full bg-black rounded-[12px] overflow-hidden shadow-inner ring-1 ring-white/10">
              {screenshot ? (
                <img src={screenshot} alt="Tablet Screenshot" className="w-full h-full object-contain object-center" />
              ) : (
                <div className="w-full h-full bg-[#090D16] text-white p-4 pt-8 flex flex-col justify-between">
                  <div className="h-5 w-28 bg-white/20 rounded-md" />
                  <div className="h-28 bg-gradient-to-br from-indigo-500/20 to-purple-500/20 border border-white/10 rounded-xl p-3" />
                  <div className="w-24 h-1 bg-white/30 rounded-full mx-auto" />
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // LANDSCAPE IPHONE CHASSIS
  if (isLandscape) {
    const landW = isPhone55 ? 468 : 542;
    const landH = isPhone55 ? 272 : 260;
    return (
      <div data-device-frame data-device-family="iphone_landscape"
        className={`relative transition-transform duration-200 select-none ${getShadow()} ${className}`}
        style={{
          transform: transform3d,
          transformOrigin: 'center center',
          transformStyle: 'preserve-3d',
        }}
      >
        <div
          className={`relative ${isPhone55 ? 'w-[468px] h-[272px] rounded-[28px]' : 'w-[542px] h-[260px] rounded-[40px]'} p-[3px] ${getBezelGradient()} shadow-inner`}
          style={fitLandscapeFrame(landW, landH)}
        >
          <div className={`relative w-full h-full bg-[#0B0B0D] ${isPhone55 ? 'rounded-[25px]' : 'rounded-[37px]'} p-[7px] ring-1 ring-black/80`}>
            <div className={`relative w-full h-full bg-black ${isPhone55 ? 'rounded-[16px]' : 'rounded-[24px]'} overflow-hidden shadow-inner ring-1 ring-white/10`}>
              {!screenshot && !isPhone55 && (
                <div className="absolute left-[11px] top-1/2 -translate-y-1/2 w-[24px] h-[78px] bg-black rounded-full z-30 flex flex-col items-center justify-between py-2.5 ring-1 ring-[#1C1C1E]">
                  <div className="w-[8px] h-[8px] rounded-full bg-[#0A0D18] ring-1 ring-[#181E33]" />
                  <div className="w-[7px] h-[7px] rounded-full bg-[#0B0D13] opacity-80" />
                </div>
              )}
              {screenshot ? (
                <img
                  src={screenshot}
                  alt="Landscape App Screenshot"
                  className="w-full h-full object-contain object-center"
                  crossOrigin="anonymous"
                />
              ) : (
                <div className="w-full h-full bg-[#090D16] text-white p-5 pl-12 flex flex-col justify-between font-sans">
                  <div className="h-5 w-32 bg-white/20 rounded-md" />
                  <div className="h-24 bg-gradient-to-br from-indigo-500/20 to-purple-500/20 border border-white/10 rounded-2xl" />
                  <div className="w-28 h-1 bg-white/30 rounded-full mx-auto" />
                </div>
              )}
              <div className="pointer-events-none absolute inset-0 bg-gradient-to-tr from-transparent via-white/[0.04] to-transparent" />
            </div>
          </div>
        </div>
      </div>
    );
  }

  // DEFAULT: PHONE CHASSIS (IPHONE / ANDROID)
  return (
    <div data-device-frame
      className={`relative transition-transform duration-200 select-none ${getShadow()} ${className}`}
      style={{
        transform: transform3d,
        transformOrigin: 'center center',
        transformStyle: 'preserve-3d',
      }}
    >
      {/* Outer Chassis */}
      <div className={`relative ${isPhone55 ? 'w-[320px] h-[560px] rounded-[34px]' : 'w-[340px] h-[716px] rounded-[48px]'} p-[3px] ${getBezelGradient()} shadow-inner`}>
        {/* Antenna bands */}
        <div className="absolute top-[80px] -left-[2px] w-[3px] h-[8px] bg-black/40 rounded-r-sm" />
        <div className="absolute top-[80px] -right-[2px] w-[3px] h-[8px] bg-black/40 rounded-l-sm" />
        <div className="absolute bottom-[120px] -left-[2px] w-[3px] h-[8px] bg-black/40 rounded-r-sm" />
        <div className="absolute bottom-[120px] -right-[2px] w-[3px] h-[8px] bg-black/40 rounded-l-sm" />

        {/* Buttons */}
        <div className="absolute top-[115px] -left-[4px] w-[4px] h-[28px] bg-[#2E2E32] rounded-l-sm" />
        <div className="absolute top-[160px] -left-[4px] w-[4px] h-[50px] bg-[#2E2E32] rounded-l-sm" />
        <div className="absolute top-[225px] -left-[4px] w-[4px] h-[50px] bg-[#2E2E32] rounded-l-sm" />
        <div className="absolute top-[175px] -right-[4px] w-[4px] h-[75px] bg-[#2E2E32] rounded-r-sm" />

        {/* Inner Black Display Bezel */}
        <div className={`relative w-full h-full bg-[#0B0B0D] ${isPhone55 ? 'rounded-[31px]' : 'rounded-[45px]'} p-[7px] ring-1 ring-black/80`}>
          {/* Inner Screen Viewport */}
          <div className={`relative w-full h-full bg-black ${isPhone55 ? 'rounded-[14px]' : 'rounded-[32px]'} overflow-hidden shadow-inner ring-1 ring-white/10`}>
            {/* Dynamic Island or Android Punch-Hole on mockups only */}
            {!screenshot && !isPhone55 && (isAndroidPhone ? (
              <div className="absolute top-[14px] left-1/2 -translate-x-1/2 w-3.5 h-3.5 bg-black rounded-full z-30 ring-1 ring-[#2A2A2E] flex items-center justify-center">
                <div className="w-1.5 h-1.5 rounded-full bg-[#111827]" />
              </div>
            ) : (
              <div className="absolute top-[11px] left-1/2 -translate-x-1/2 w-[98px] h-[28px] bg-black rounded-full z-30 flex items-center justify-between px-3 ring-1 ring-[#1C1C1E]">
                <div className="w-[10px] h-[10px] rounded-full bg-[#0A0D18] ring-1 ring-[#181E33] flex items-center justify-center">
                  <div className="w-[4px] h-[4px] rounded-full bg-[#1A2645]/80" />
                </div>
                <div className="w-[8px] h-[8px] rounded-full bg-[#0B0D13] opacity-80" />
              </div>
            ))}

            {/* Screenshot Content or High-Fidelity Mock Placeholder */}
            {screenshot ? (
              <img
                src={screenshot}
                alt="App Screenshot"
                className="w-full h-full object-contain object-center"
                crossOrigin="anonymous"
              />
            ) : (
            <div className="w-full h-full bg-[#090D16] text-white p-5 pt-12 flex flex-col justify-between font-sans">
              <div>
                <div className="flex items-center justify-between text-xs text-white/50 mb-6">
                  <span>9:41</span>
                  <div className="flex items-center space-x-1">
                    <span className="w-2.5 h-2.5 rounded-full bg-white/40" />
                    <span className="w-2.5 h-2.5 rounded-full bg-white/40" />
                    <span className="w-4 h-2.5 border border-white/40 rounded-sm" />
                  </div>
                </div>

                <div className="space-y-4">
                  <div className="h-6 w-32 bg-white/20 rounded-md animate-pulse" />
                  <div className="h-32 bg-gradient-to-br from-indigo-500/20 to-purple-500/20 border border-white/10 rounded-2xl p-4 flex flex-col justify-between">
                    <div className="h-4 w-24 bg-white/30 rounded" />
                    <div className="flex items-baseline space-x-2">
                      <span className="text-3xl font-bold tracking-tight">87%</span>
                      <span className="text-xs text-emerald-400 font-medium">+14% vs last week</span>
                    </div>
                    <div className="h-2 w-full bg-white/10 rounded-full overflow-hidden">
                      <div className="h-full bg-gradient-to-r from-indigo-500 to-emerald-400 w-[87%]" />
                    </div>
                  </div>

                  <div className="space-y-2 pt-2">
                    <div className="h-14 bg-white/5 border border-white/5 rounded-xl p-3 flex items-center justify-between">
                      <div className="flex items-center space-x-3">
                        <div className="w-8 h-8 rounded-lg bg-indigo-500/30 flex items-center justify-center text-xs">⚡️</div>
                        <div className="space-y-1">
                          <div className="h-3 w-20 bg-white/40 rounded" />
                          <div className="h-2 w-12 bg-white/20 rounded" />
                        </div>
                      </div>
                      <span className="text-xs font-semibold text-indigo-300">Active</span>
                    </div>

                    <div className="h-14 bg-white/5 border border-white/5 rounded-xl p-3 flex items-center justify-between">
                      <div className="flex items-center space-x-3">
                        <div className="w-8 h-8 rounded-lg bg-pink-500/30 flex items-center justify-center text-xs">🎯</div>
                        <div className="space-y-1">
                          <div className="h-3 w-24 bg-white/40 rounded" />
                          <div className="h-2 w-16 bg-white/20 rounded" />
                        </div>
                      </div>
                      <span className="text-xs font-semibold text-emerald-400">Done</span>
                    </div>
                  </div>
                </div>
              </div>

              {/* Home indicator bar */}
              <div className="w-32 h-1 bg-white/30 rounded-full mx-auto mb-1" />
            </div>
          )}

          {/* Screen Glare Overlay */}
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-tr from-transparent via-white/[0.04] to-transparent" />
          </div>
        </div>
      </div>
    </div>
  );
};
