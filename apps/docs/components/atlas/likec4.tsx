'use client';

import dynamic from 'next/dynamic';
import { useDiagramTheme } from './use-diagram-theme';
import type { $ViewId } from './sample.generated';

const LikeC4View = dynamic(() => import('./sample.generated').then((module) => module.LikeC4View), {
  ssr: false,
  loading: () => <p role="status" className="p-4 text-fd-muted-foreground">도식을 불러오는 중입니다.</p>,
});

export function LikeC4({ viewId, label }: { viewId: $ViewId; label: string }) {
  const theme = useDiagramTheme();

  return (
    <div role="region" aria-label={label} className="relative h-96 rounded-lg border bg-fd-card">
      {theme ? (
        <LikeC4View
          viewId={viewId}
          colorScheme={theme}
          keepAspectRatio={false}
          injectFontCss={false}
        />
      ) : (
        <p role="status" className="p-4 text-fd-muted-foreground">도식을 불러오는 중입니다.</p>
      )}
      <noscript>
        <p className="p-4 text-fd-muted-foreground">도식을 보려면 자바스크립트를 켜 주세요.</p>
      </noscript>
    </div>
  );
}
