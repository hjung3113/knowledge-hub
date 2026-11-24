'use client';

import dynamic from 'next/dynamic';
import { useDiagramTheme } from './use-diagram-theme';
import type { $ViewId as SampleViewId } from './sample.generated';
import type { $ViewId as PlatformViewId } from './platform.generated';

function DiagramLoading() {
  return <p role="status" className="p-4 text-fd-muted-foreground">도식을 불러오는 중입니다.</p>;
}

const SampleView = dynamic(() => import('./sample.generated').then((module) => module.LikeC4View), {
  ssr: false,
  loading: DiagramLoading,
});
const PlatformView = dynamic(() => import('./platform.generated').then((module) => module.LikeC4View), {
  ssr: false,
  loading: DiagramLoading,
});

type LikeC4Props = { label: string } & (
  | { model?: 'sample'; viewId: SampleViewId }
  | { model: 'platform'; viewId: PlatformViewId }
);

export function LikeC4(props: LikeC4Props) {
  const theme = useDiagramTheme();
  const viewProps = { keepAspectRatio: false, injectFontCss: false };

  return (
    <div role="region" aria-label={props.label} className="relative h-96 rounded-lg border bg-fd-card">
      {theme ? (props.model === 'platform'
        ? <PlatformView {...viewProps} colorScheme={theme} viewId={props.viewId} />
        : <SampleView {...viewProps} colorScheme={theme} viewId={props.viewId} />
      ) : <DiagramLoading />}
      <noscript>
        <p className="p-4 text-fd-muted-foreground">도식을 보려면 자바스크립트를 켜 주세요.</p>
      </noscript>
    </div>
  );
}
