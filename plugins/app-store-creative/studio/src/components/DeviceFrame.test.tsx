import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { DeviceFrame } from './DeviceFrame';

// Captured Mac windows already contain their own native title bar and controls.
describe('Mac product-window framing', () => {
  it('presents the complete captured window without fabricated traffic lights', () => {
    const markup = renderToStaticMarkup(
      <DeviceFrame target="mac_16_10" screenshot="/real-window.png" />,
    );
    expect(markup).toContain('/real-window.png');
    expect(markup).not.toContain('#FF5F56');
    expect(markup).toContain('object-contain');
  });
});

it('preserves a native floating window without a wide artificial bezel', () => {
  const markup = renderToStaticMarkup(
    <DeviceFrame target="mac_16_10" screenshot="/quick-paste.png" nativeWindow maxWidth={320} maxHeight={360} />,
  );
  expect(markup).toContain('data-native-window="true"');
  expect(markup).toContain('max-width:320px');
  expect(markup).toContain('max-height:360px');
  expect(markup).not.toContain('bg-[#121214]');
  expect(markup).not.toContain('p-[8px]');
});

describe('landscape, iPhone Duo, and App Clip device frames', () => {
  it('renders dedicated chassis for landscape iPhone and iPad', () => {
    const iphoneLand = renderToStaticMarkup(<DeviceFrame target="iphone_6_9_landscape" screenshot="/land.png" />);
    expect(iphoneLand).toContain('data-device-family="iphone_landscape"');
    expect(iphoneLand).toContain('/land.png');

    const ipadLand = renderToStaticMarkup(<DeviceFrame target="ipad_13_landscape" screenshot="/ipad-land.png" />);
    expect(ipadLand).toContain('data-device-family="ipad_landscape"');
    expect(ipadLand).toContain('/ipad-land.png');

    const ipadConstrained = renderToStaticMarkup(
      <DeviceFrame target="ipad_13_landscape" screenshot="/ipad-land.png" maxWidth={352} maxHeight={360} />,
    );
    expect(ipadConstrained).toContain('width:352px');
    expect(ipadConstrained).toContain('height:268px');
    expect(ipadConstrained).toContain('bg-[#0B0B0D]');
    expect(ipadConstrained).toContain('object-contain');
  });

  it('renders distinct outer and inner iPhone Duo frames with portrait and landscape orientations', () => {
    const outer = renderToStaticMarkup(<DeviceFrame target="iphone_duo_outer" screenshot="/outer.png" />);
    expect(outer).toContain('data-device-family="iphone_duo_outer"');
    expect(outer).toContain('w-[328px] h-[468px]');
    expect(outer).toContain('object-contain');

    const inner = renderToStaticMarkup(<DeviceFrame target="iphone_duo_inner" screenshot="/inner.png" />);
    expect(inner).toContain('data-device-family="iphone_duo_inner"');
    expect(inner).toContain('w-[420px] h-[588px]');

    const innerLand = renderToStaticMarkup(<DeviceFrame target="iphone_duo_inner_landscape" screenshot="/inner-land.png" />);
    expect(innerLand).toContain('data-device-family="iphone_duo_inner"');
    expect(innerLand).toContain('w-[560px] h-[400px]');
  });

  it('separates light-mode screenshots with a dark inner bezel and avoids overlapping fake cutouts', () => {
    const iphoneLand = renderToStaticMarkup(<DeviceFrame target="iphone_6_9_landscape" screenshot="/land.png" />);
    expect(iphoneLand).toContain('bg-[#0B0B0D]');
    expect(iphoneLand).toContain('object-contain');
    expect(iphoneLand).not.toContain('w-[24px] h-[78px]');

    const outer = renderToStaticMarkup(<DeviceFrame target="iphone_duo_outer" screenshot="/outer.png" />);
    expect(outer).toContain('bg-[#0B0B0D]');
    expect(outer).not.toContain('top-[12px] right-[14px]');
  });

  it('renders clean borderless 3:2 frame without cropping for App Clip header card', () => {
    const appClip = renderToStaticMarkup(<DeviceFrame target="app_clip_header" screenshot="/clip.png" maxWidth={390} maxHeight={260} />);
    expect(appClip).toContain('data-device-family="app_clip"');
    expect(appClip).toContain('aspect-[3/2]');
    expect(appClip).toContain('width:390px;height:260px');
    expect(appClip).toContain('object-contain');
    expect(appClip).toContain('/clip.png');
  });

  it('renders dedicated compact frames for watch_ultra and 16:9 iphone_5_5', () => {
    const watch = renderToStaticMarkup(<DeviceFrame target="watch_ultra" screenshot="/watch.png" />);
    expect(watch).toContain('data-device-family="watch_ultra"');
    expect(watch).toContain('w-[136px] h-[162px]');
    expect(watch).toContain('object-contain');

    const p55 = renderToStaticMarkup(<DeviceFrame target="iphone_5_5" screenshot="/p55.png" />);
    expect(p55).toContain('w-[320px] h-[560px]');

    const p55Land = renderToStaticMarkup(<DeviceFrame target="iphone_5_5_landscape" screenshot="/p55-land.png" />);
    expect(p55Land).toContain('w-[468px] h-[272px]');
  });

  it('renders borderless zero-crop showcase surfaces for iOS Header and Search creative placements', () => {
    const header = renderToStaticMarkup(<DeviceFrame target="ios_product_page_header" screenshot="/hero.png" maxWidth={420} maxHeight={220} />);
    expect(header).toContain('data-device-family="creative_header"');
    expect(header).toContain('object-contain');
    expect(header).toContain('/hero.png');

    const search = renderToStaticMarkup(<DeviceFrame target="ios_search_results" screenshot="/search.png" maxWidth={360} maxHeight={180} />);
    expect(search).toContain('data-device-family="creative_search"');
    expect(search).toContain('object-contain');

    const univ = renderToStaticMarkup(<DeviceFrame target="ios_header_search_universal" screenshot="/univ.png" maxWidth={400} maxHeight={225} />);
    expect(univ).toContain('data-device-family="creative_universal"');
    expect(univ).toContain('object-contain');
  });
});
