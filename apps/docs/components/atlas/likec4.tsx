'use client';

import dynamic from 'next/dynamic';
import { Fragment, useState, useSyncExternalStore } from 'react';
import type { ReactNode } from 'react';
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

type LikeC4Props = { label: string; frame?: 'tall' | 'dense'; children?: ReactNode } & (
  | { model?: 'sample'; viewId: SampleViewId }
  | { model: 'platform'; viewId: PlatformViewId }
);

const frameSizes = {
  standard: 'h-96',
  tall: 'h-[28rem] sm:h-[36rem]',
  dense: 'h-[32rem] sm:h-[50rem]',
};

const mobileQuery = '(width < 40rem)';

function subscribeToMobile(onChange: () => void) {
  const query = window.matchMedia(mobileQuery);
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
}

function isMobile() {
  return window.matchMedia(mobileQuery).matches;
}

const viewProps = {
  keepAspectRatio: false,
  injectFontCss: false,
  pannable: true,
  zoomable: true,
  controls: true,
  browser: { controls: true, reactFlowProps: { zoomOnScroll: false, preventScrolling: false } },
  reactFlowProps: { zoomOnScroll: false, preventScrolling: false, nodesFocusable: true },
};

export function LikeC4(props: LikeC4Props) {
  const theme = useDiagramTheme();
  const mobile = useSyncExternalStore(subscribeToMobile, isMobile, () => true);
  const [open, setOpen] = useState(false);
  const disclosure = mobile && props.model === 'platform';
  const evidence = <Fragment key="evidence">{props.children}</Fragment>;
  const diagram = (
    <div role="region" aria-label={props.label} className={`not-prose relative min-w-0 rounded-lg border bg-fd-card ${frameSizes[props.frame ?? 'standard']}`}>
      {disclosure && !open ? null : theme ? (props.model === 'platform'
        ? <PlatformView {...viewProps} colorScheme={theme} viewId={props.viewId} />
        : <SampleView {...viewProps} colorScheme={theme} viewId={props.viewId} />
      ) : <DiagramLoading />}
      <noscript>
        <p className="p-4 text-fd-muted-foreground">도식을 보려면 자바스크립트를 켜 주세요.</p>
      </noscript>
    </div>
  );

  return disclosure ? (
    <>
      {evidence}
      <details className="hub-likec4-disclosure not-prose" onToggle={(event) => setOpen(event.currentTarget.open)}>
        <summary aria-label={`도식 보기 · ${props.label}`}>도식 보기</summary>
        {diagram}
      </details>
    </>
  ) : <>{diagram}{evidence}</>;
}
