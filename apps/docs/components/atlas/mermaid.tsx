'use client';

import { useEffect, useId, useState } from 'react';
import { useDiagramTheme } from './use-diagram-theme';

export function Mermaid({ chart }: { chart: string }) {
  const id = `mermaid-${useId().replace(/[^\w-]/g, '')}`;
  const theme = useDiagramTheme();
  const [result, setResult] = useState<{ svg: string } | { error: true }>();

  useEffect(() => {
    if (!theme) return;
    let active = true;

    async function render() {
      try {
        const { default: mermaid } = await import('mermaid');
        if (!active) return;
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: 'strict',
          fontFamily: 'sans-serif',
          htmlLabels: false,
        });
        // Per-diagram configuration stays with the render when both charts update together.
        const source = `---\nconfig:\n  theme: ${theme === 'dark' ? 'dark' : 'default'}\n---\n${chart}`;
        const { svg } = await mermaid.render(`${id}-${theme}`, source);
        if (active) setResult({ svg });
      } catch {
        if (active) setResult({ error: true });
      }
    }

    void render();
    return () => { active = false; };
  }, [chart, id, theme]);

  return (
    <div className="not-prose overflow-x-auto rounded-lg border bg-fd-card p-4">
      {result && 'svg' in result ? (
        <div className="[&>svg]:mx-auto [&>svg]:min-w-72" dangerouslySetInnerHTML={{ __html: result.svg }} />
      ) : (
        <p role="status" className="text-fd-muted-foreground">
          {result ? '도식을 표시할 수 없습니다.' : '도식을 불러오는 중입니다.'}
        </p>
      )}
      <noscript>
        <p className="text-fd-muted-foreground">도식을 보려면 자바스크립트를 켜 주세요.</p>
      </noscript>
    </div>
  );
}
