import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CardView } from './CardView';

const render = (index: number, connected: boolean, customBackground = false) => renderToStaticMarkup(
  <CardView card={{ id: 'history', headline: 'Find your clips', screenshot: '/history.png',
    ...(customBackground ? { customBackground: { type: 'solid' as const, colors: ['#ffffff'] } } : {}) }}
    index={index} totalCards={5} connected={connected} target="mac_16_10"
    theme={{ stylePreset: 'liquid_glass', background: { type: 'solid', colors: ['#000000'] } }} isExport />
);

describe('connected screenshot backgrounds', () => {
  it('exports successive slices of one full-width background', () => {
    expect(render(0, true)).toContain('data-background-track="connected"');
    expect(render(0, true)).toContain('width:3600px');
    expect(render(1, true)).toContain('left:-720px');
    expect(render(4, true)).toContain('left:-2880px');
  });
  it('preserves independent backgrounds when disconnected or customized', () => {
    expect(render(1, false)).toContain('data-background-track="isolated"');
    expect(render(1, false)).not.toContain('left:-720px');
    expect(render(1, true, true)).toContain('data-background-track="isolated"');
  });
});

it('uses side composition only for native Mac layouts', () => {
  const card = { id: 'quick-paste', headline: 'Paste without switching', screenshot: '/panel.png', layout: 'mac_native_left' as const };
  const theme = { background: { type: 'solid' as const, colors: ['#111111'] } };
  const mac = renderToStaticMarkup(<CardView card={card} index={0} target="mac_16_10" theme={theme} isExport />);
  expect(mac).toContain('data-native-window="true"');
  expect(mac).toContain('max-height:360px');
  expect(mac).toContain('text-left w-[240px]');
  const phone = renderToStaticMarkup(<CardView card={card} index={0} target="iphone_6_9" theme={theme} isExport />);
  expect(phone).not.toContain('data-native-window="true"');
  expect(phone).not.toContain('text-left w-[240px]');
});

it('renders the localized product capture with the localized headline', () => {
  const markup = renderToStaticMarkup(<CardView
    card={{ id: 'history', headline: 'Find clips', screenshot: '/en.png' }} index={0}
    target="mac_16_10" theme={{ background: { type: 'solid', colors: ['#000000'] } }}
    localizedText={{ headline: 'Find clips in Chinese', screenshot: '/zh.png' }} isExport />);
  expect(markup).toContain('/zh.png');
  expect(markup).not.toContain('/en.png');
});

it('does not restore an explicitly cleared localized subheadline', () => {
  const markup = renderToStaticMarkup(<CardView
    card={{ id: 'hero', headline: 'English', subheadline: 'Default subheadline' }} index={0}
    target="iphone_6_9" theme={{ background: { type: 'solid', colors: ['#000'] } }}
    localizedText={{ headline: 'Chinese', subheadline: '' }} isExport />);
  expect(markup).not.toContain('Default subheadline');
});


it('keeps markup in user copy as literal text', () => {
  const markup = renderToStaticMarkup(<CardView card={{ id: 'safe', headline: '<script>alert("copy")</script>',
    subheadline: '<b>Still text</b>', layout: 'pure_text' }} index={0} target="iphone_6_9"
    theme={{ background: { type: 'solid', colors: ['#111111'] } }} isExport />);
  expect(markup).toContain('&lt;script&gt;');
  expect(markup).toContain('&lt;b&gt;Still text&lt;/b&gt;');
  expect(markup).not.toContain('<script>');
});

it('defaults desktop captures to native windows and preserves explicit compositions', () => {
  expect(render(0, false)).toContain('data-native-window="true"');
  const markup = renderToStaticMarkup(<CardView card={{id:'hero',headline:'Hello',screenshot:'/capture.png',layout:'phone_bottom'}}
    index={0} target="mac_16_10" theme={{background:{type:'solid',colors:['#000']}}} isExport />);
  expect(markup).not.toContain('data-native-window="true"');
});

it('allows user background angle to override preset background angle', () => {
  const markup = renderToStaticMarkup(
    <CardView
      card={{ id: 'angle-test', headline: 'Custom Angle' }}
      index={0}
      target="mac_16_10"
      theme={{ stylePreset: 'liquid_glass', background: { type: 'gradient', angle: 45 } }}
      isExport
    />
  );
  expect(markup).toContain('linear-gradient(45deg');
});

it('renders editable subheadline placeholder in interactive mode with onUpdateText', () => {
  const markup = renderToStaticMarkup(
    <CardView
      card={{ id: 'placeholder-test', headline: 'Headline Only' }}
      index={0}
      target="mac_16_10"
      theme={{ background: { type: 'solid', colors: ['#000'] } }}
      onUpdateText={() => {}}
    />
  );
  expect(markup).toContain('Add subheadline...');
  expect(markup).toContain('contentEditable="true"');
});

it('renders export container directly at base canvas dimensions without scale transform', () => {
  const markup = renderToStaticMarkup(
    <CardView
      card={{ id: 'retina', headline: 'Sharp Retina' }}
      index={0}
      target="mac_16_10"
      theme={{ background: { type: 'solid', colors: ['#000'] } }}
      isExport
    />
  );
  expect(markup).toContain('width:720px;height:450px');
  expect(markup).not.toContain('transform:scale');
});

describe('landscape, iPhone Duo, and App Clip card layouts', () => {
  it('renders landscape_hero and landscape_left/right at exact base canvas dimensions', () => {
    const theme = { background: { type: 'solid' as const, colors: ['#111'] } };
    const hero = renderToStaticMarkup(
      <CardView card={{ id: 'land-hero', headline: 'Play in landscape', screenshot: '/land.png', layout: 'landscape_hero' }}
        index={0} target="iphone_6_9_landscape" theme={theme} isExport />
    );
    expect(hero).toContain('width:956px;height:440px');
    expect(hero).toContain('data-device-family="iphone_landscape"');

    const sideLeft = renderToStaticMarkup(
      <CardView card={{ id: 'land-left', headline: 'Split keys', screenshot: '/ipad.png', layout: 'landscape_left' }}
        index={0} target="ipad_13_landscape" theme={theme} isExport />
    );
    expect(sideLeft).toContain('width:688px;height:516px');
    expect(sideLeft).toContain('flex-row items-center');
    expect(sideLeft).toContain('data-device-family="ipad_landscape"');

    const sideRight = renderToStaticMarkup(
      <CardView card={{ id: 'land-right', headline: 'Unfold story', screenshot: '/duo.png', layout: 'landscape_right' }}
        index={0} target="iphone_duo_inner_landscape" theme={theme} isExport />
    );
    expect(sideRight).toContain('width:951px;height:669px');
    expect(sideRight).toContain('flex-row-reverse items-center');
    expect(sideRight).toContain('data-device-family="iphone_duo_inner"');
  });

  it('renders app_clip_banner at exact 600x400 base canvas for 1800x1200 export and compact watch_ultra card', () => {
    const markup = renderToStaticMarkup(
      <CardView card={{ id: 'clip', headline: 'Instant App Clip', screenshot: '/clip.png' }}
        index={0} target="app_clip_header" theme={{ background: { type: 'solid', colors: ['#111'] } }} isExport />
    );
    expect(markup).toContain('width:600px;height:400px');
    expect(markup).toContain('data-device-family="app_clip"');
    expect(markup).toContain('width:390px;height:260px');

    const watchMarkup = renderToStaticMarkup(
      <CardView card={{ id: 'watch', headline: 'Glanceable', screenshot: '/watch.png' }}
        index={0} target="watch_ultra" theme={{ background: { type: 'solid', colors: ['#111'] } }} isExport />
    );
    expect(watchMarkup).toContain('width:205px;height:251px');
    expect(watchMarkup).toContain('data-device-family="watch_ultra"');
  });

  it('renders Art Safe Area guide in interactive Studio and hides overlay chrome during export', () => {
    const interactiveHeader = renderToStaticMarkup(
      <CardView card={{ id: 'header', headline: 'Your Workspace Reimagined', screenshot: '/ui.png' }}
        index={0} target="ios_product_page_header" theme={{ background: { type: 'solid', colors: ['#0F172A'] } }} />
    );
    expect(interactiveHeader).toContain('width:1920px;height:823px');
    expect(interactiveHeader).toContain('data-safe-area="true"');
    expect(interactiveHeader).toContain('Art Safe Area');
    expect(interactiveHeader).toContain('data-device-family="creative_header"');

    const exportHeader = renderToStaticMarkup(
      <CardView card={{ id: 'header', headline: 'Your Workspace Reimagined', screenshot: '/ui.png' }}
        index={0} target="ios_product_page_header" theme={{ background: { type: 'solid', colors: ['#0F172A'] } }} isExport />
    );
    expect(exportHeader).toContain('width:1920px;height:823px');
    expect(exportHeader).not.toContain('Art Safe Area');

    const exportSearch = renderToStaticMarkup(
      <CardView card={{ id: 'search', headline: 'Instant AI Search', screenshot: '/search.png' }}
        index={0} target="ios_search_results" theme={{ background: { type: 'solid', colors: ['#0F172A'] } }} isExport />
    );
    expect(exportSearch).toContain('width:960px;height:640px');
    expect(exportSearch).toContain('data-device-family="creative_search"');
  });

  it('renders ambient backdrop, image scrim, CJK keep-all wrapping, and non-export crop preview overlays', () => {
    const ambient = renderToStaticMarkup(
      <CardView card={{ id: 'header', headline: '按下字母，遇见动物伙伴', subheadline: '真实发音陪孩子边玩边学', screenshot: '/ui.png' }}
        index={0} target="ios_header_search_universal"
        theme={{ background: { type: 'gradient', colors: ['#0A0E1A', '#311042'] } }}
        cropPreview="iphone_portrait" />
    );
    expect(ambient).toContain('data-creative-backdrop="ambient"');
    expect(ambient).toContain('data-crop-preview="iphone_portrait"');
    expect(ambient).toContain('word-break:keep-all');
    expect(ambient).toContain('overflow-wrap:break-word');

    const exported = renderToStaticMarkup(
      <CardView card={{ id: 'header', headline: 'Hero Header', screenshot: '/ui.png', customBackground: { type: 'image', imageUrl: '/art.png' } }}
        index={0} target="ios_product_page_header"
        theme={{ background: { type: 'solid', colors: ['#000000'] } }}
        cropPreview="iphone_portrait"
        isExport />
    );
    expect(exported).toContain('data-creative-backdrop="image-scrim"');
    expect(exported).not.toContain('data-crop-preview');
  });

  it('renders creative badges, left-flank auxiliary art, expands hero area beyond Safe Area, and omits neon purple orbs', () => {
    const markup = renderToStaticMarkup(
      <CardView
        card={{
          id: 'editorial-header',
          headline: 'Every Key Brings a Friend',
          subheadline: 'Bilingual phonics',
          screenshot: '/hero.png',
          auxiliaryScreenshot: '/picnic.png',
          badges: ['26 Animal Friends', 'No Ads · Local-First'],
        }}
        index={0}
        target="ios_product_page_header"
        theme={{ background: { type: 'gradient', colors: ['#09222B', '#2B6E4F'] } }}
        isExport
      />
    );
    expect(markup).toContain('data-creative-badge="true"');
    expect(markup).toContain('26 Animal Friends');
    expect(markup).toContain('No Ads · Local-First');
    expect(markup).toContain('data-auxiliary-art="true"');
    expect(markup).toContain('/picnic.png');
    expect(markup).not.toContain('bg-indigo-500/20');
    expect(markup).not.toContain('bg-purple-500/20');
    // Copy sits on left half of Safe Area (548.5px), hero showcase starts clear of copy and spans right Auxiliary Area (976px + ~900px)
    expect(markup).toContain('left:548.5px');
    expect(markup).toContain('left:975.5px');
    expect(markup).toContain('width:900.5px');
  });

  it('omits ambient screenshot backdrop when creative card layout is pure_text', () => {
    const pureTextCreative = renderToStaticMarkup(
      <CardView
        card={{
          id: 'pure-text-header',
          headline: 'Text-only Header',
          layout: 'pure_text',
          screenshot: '/stale-capture.png',
        }}
        index={0}
        target="ios_product_page_header"
        theme={{ background: { type: 'gradient', colors: ['#09222B', '#2B6E4F'] } }}
        isExport
      />
    );
    expect(pureTextCreative).not.toContain('data-creative-backdrop="ambient"');
    expect(pureTextCreative).not.toContain('/stale-capture.png');
  });
});


