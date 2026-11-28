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
const ConnectionHighlight = dynamic(() => import('./likec4-highlight').then((module) => module.ConnectionHighlight), {
  ssr: false,
});

type LikeC4Props = { label: string; frame?: 'tall' | 'dense'; children?: ReactNode } & (
  | { model?: 'sample'; viewId: SampleViewId }
  | { model: 'platform'; viewId: PlatformViewId }
);

const frameSizes = {
  standard: 'h-96',
  tall: 'h-[32rem] sm:h-[44rem]',
  dense: 'h-[40rem] sm:h-[80rem]',
};

const mobileQuery = '(width < 40rem)';
const reducedMotionQuery = '(prefers-reduced-motion: reduce)';

function subscribeToReducedMotion(onChange: () => void) {
  const query = window.matchMedia(reducedMotionQuery);
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
}

function prefersReducedMotion() {
  return window.matchMedia(reducedMotionQuery).matches;
}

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
  enableRelationshipDetails: true,
  enableRelationshipBrowser: false,
  reactFlowProps: {
    zoomOnScroll: false,
    panOnScroll: false,
    preventScrolling: false,
    nodesFocusable: true,
    edgesFocusable: true,
  },
};

const modelBrowser = {
  controls: true,
  reactFlowProps: { zoomOnScroll: false, preventScrolling: false },
};

export function LikeC4(props: LikeC4Props) {
  const theme = useDiagramTheme();
  const mobile = useSyncExternalStore(subscribeToMobile, isMobile, () => true);
  const reducedMotion = useSyncExternalStore(subscribeToReducedMotion, prefersReducedMotion, () => false);
  const [open, setOpen] = useState(false);
  const disclosure = mobile && props.model === 'platform';
  const evidence = <Fragment key="evidence">{props.children}</Fragment>;
  // The pinned popup has no programmatic opener. Preserve canvas-click
  // exploration in the sample and platform map, and reserve focus for Finding.
  const focusMode = props.model === 'platform' && props.viewId.startsWith('finding_');
  const interactionProps = {
    browser: focusMode ? false as const : modelBrowser,
    enableFocusMode: focusMode && !reducedMotion,
    reactFlowProps: {
      ...viewProps.reactFlowProps,
      // Relationship details still need edge selection with native focus disabled.
      elementsSelectable: focusMode || undefined,
    },
  };
  const highlight = <ConnectionHighlight key={`${props.model}:${props.viewId}`} stationaryFocus={focusMode && reducedMotion} />;
  const diagram = (
    <div role="region" aria-label={props.label} className={`hub-likec4-diagram not-prose relative min-w-0 rounded-lg border bg-fd-card ${frameSizes[props.frame ?? 'standard']}`}>
      {disclosure && !open ? null : theme ? (props.model === 'platform'
        ? <PlatformView {...viewProps} {...interactionProps} colorScheme={theme} viewId={props.viewId}>{highlight}</PlatformView>
        : <SampleView {...viewProps} {...interactionProps} colorScheme={theme} viewId={props.viewId}>{highlight}</SampleView>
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
