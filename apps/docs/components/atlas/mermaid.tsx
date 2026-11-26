'use client';

import { useEffect, useId, useRef, useState } from 'react';
import { erOverview } from '@/lib/er-overview.mjs';
import { useDiagramTheme } from './use-diagram-theme';

const palettes = {
  light: { text: '#18181b', surface: '#f4f4f5', accent: '#e4e4e7', line: '#52525b' },
  dark: { text: '#f4f4f5', surface: '#27272a', accent: '#3f3f46', line: '#a1a1aa' },
};

const overviewThreshold = 0.6;
const zoomStep = 1.25;
const minZoom = 0.125;
const maxZoom = 4;

type Diagram = { svg: string; width: number; height: number };
type DiagramViews = { inline: Diagram; detail: Diagram };
type DatabaseErLayout = 'standard' | 'vertical' | 'roomy' | 'compact';

// At 1280px the database article has 950px of diagram space. Leave room
// for font metrics to vary and avoid stretching narrow diagrams vertically.
const databaseErWidth = 930;
const databaseErAspect = 1.4;

function databaseErFit({ width, height }: Diagram) {
  return width <= databaseErWidth && height / width <= databaseErAspect;
}

function readDiagram(svg: string): Diagram {
  const root = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement;
  const [, , width, height] = root.getAttribute('viewBox')?.trim().split(/[\s,]+/).map(Number) ?? [];
  if (root.localName !== 'svg' || !Number.isFinite(width) || width <= 0 || !Number.isFinite(height) || height <= 0) {
    throw new Error('Mermaid returned an SVG without a usable viewBox');
  }
  return { svg, width, height };
}

function renderSource(chart: string, theme: keyof typeof palettes, compactEr = false, erLayout: DatabaseErLayout = 'standard') {
  const { text, surface, accent, line } = palettes[theme];
  const variables = {
    darkMode: theme === 'dark',
    primaryColor: surface, primaryTextColor: text, primaryBorderColor: line,
    secondaryColor: accent, secondaryTextColor: text,
    tertiaryColor: accent, tertiaryTextColor: text,
    mainBkg: surface, textColor: text, nodeTextColor: text, nodeBorder: line, lineColor: line,
    actorBkg: surface, actorTextColor: text, actorBorder: line, actorLineColor: line,
    signalTextColor: text, signalColor: line,
    labelBoxBkgColor: accent, labelBoxBorderColor: line, labelTextColor: text, loopTextColor: text,
    noteBkgColor: accent, noteTextColor: text, noteBorderColor: line,
    edgeLabelBackground: accent, erEdgeLabelBackground: accent,
  };

  const databaseReference = /^\s*%% atlas: db-reference\s*$/m.test(chart);
  const erSelfReference = /^\s*%% atlas: er-self-reference\s*$/m.test(chart);
  const roomy = erLayout === 'roomy';
  const erRankSpacing = erSelfReference ? (roomy ? 90 : 16) : (roomy ? 130 : 52);
  const erPadding = erLayout === 'compact' ? 13 : 24;
  const source = erLayout === 'vertical' ? chart.replace(/^\s*direction LR$/m, '    direction TB') : chart;
  const wrappingWidth = /^\s*%% atlas: nowrap-labels\s*$/m.test(chart) ? 360 : 260;
  // Keep the palette and sizing with each render when multiple diagrams update together.
  return [
    '---', 'config:', '  theme: base',
    `  themeVariables: ${JSON.stringify(variables)}`,
    '  layout: dagre',
    databaseReference
      ? // A generous wrap width keeps table aliases on one line.
        '  flowchart: { useMaxWidth: false, nodeSpacing: 16, rankSpacing: 64, padding: 12, diagramPadding: 16, wrappingWidth: 600 }'
      : `  flowchart: { useMaxWidth: false, nodeSpacing: 60, rankSpacing: 70, padding: 18, diagramPadding: 16, wrappingWidth: ${wrappingWidth} }`,
    '  sequence: { useMaxWidth: false, actorMargin: 70, messageMargin: 48, boxMargin: 16, boxTextMargin: 8, noteMargin: 14, diagramMarginY: 16 }',
    ...(compactEr
      ? [
        '  er: { useMaxWidth: false, diagramPadding: 24, nodeSpacing: 45, rankSpacing: 68, entityPadding: 16, minEntityWidth: 0 }',
      ]
      : databaseReference
        ? [`  er: { useMaxWidth: false, diagramPadding: ${erPadding}, nodeSpacing: 20, rankSpacing: ${erRankSpacing}, entityPadding: 10, minEntityWidth: 96, minEntityHeight: 40 }`]
        : ['  er: { useMaxWidth: false, diagramPadding: 24, nodeSpacing: 120, rankSpacing: 85, entityPadding: 18 }']),
    '---', source,
  ].join('\n');
}

export function Mermaid({ chart }: { chart: string }) {
  const id = `mermaid-${useId().replace(/[^\w-]/g, '')}`;
  const label = chart.match(/^\s*accTitle\s*:\s*(.+)$/m)?.[1].trim() ?? 'Mermaid 도식';
  const databaseReference = /^\s*%% atlas: db-reference\s*$/m.test(chart);
  const theme = useDiagramTheme();
  const [result, setResult] = useState<DiagramViews | { error: true }>();
  const [overviewWidth, setOverviewWidth] = useState<number>();
  const [zoom, setZoom] = useState(1);
  const overview = useRef<HTMLDivElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  const diagram = result && 'inline' in result ? result.inline : undefined;
  const detailDiagram = result && 'detail' in result ? result.detail : undefined;
  const hasDiagram = Boolean(diagram);
  const reducedOverview = diagram && overviewWidth !== undefined && overviewWidth / diagram.width < overviewThreshold;

  useEffect(() => {
    if (!theme) return;
    let active = true;

    async function render() {
      try {
        const { default: mermaid } = await import('mermaid');
        if (!active || !theme) return;
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: 'strict',
          fontFamily: 'sans-serif',
          htmlLabels: false,
        });
        const inlineChart = erOverview(chart);
        const renderInline = async (layout: DatabaseErLayout = 'standard') => {
          const { svg } = await mermaid.render(`${id}-${theme}-${layout}`, renderSource(inlineChart ?? chart, theme, Boolean(inlineChart), layout));
          return readDiagram(svg);
        };
        let inline = await renderInline();
        if (databaseReference && /^erDiagram$/m.test(chart) && !databaseErFit(inline)) {
          const candidates = [inline];
          const layouts: DatabaseErLayout[] = inline.width <= databaseErWidth
            ? ['roomy', 'vertical'] : ['vertical', 'compact'];
          for (const layout of layouts) {
            if (!active) return;
            const candidate = await renderInline(layout);
            candidates.push(candidate);
            if (databaseErFit(candidate)) break;
          }
          // A layout that fits at natural size takes priority over a shorter one.
          inline = candidates.find(databaseErFit)
            ?? candidates.sort((a, b) =>
              Math.max(a.width / databaseErWidth, a.height / a.width / databaseErAspect)
              - Math.max(b.width / databaseErWidth, b.height / b.width / databaseErAspect))[0];
        }
        if (!active) return;
        const detail = inlineChart
          ? readDiagram((await mermaid.render(`${id}-${theme}-detail`, renderSource(chart, theme))).svg)
          : inline;
        if (active) setResult({ inline, detail });
      } catch {
        if (active) setResult({ error: true });
      }
    }

    void render();
    return () => { active = false; };
  }, [chart, id, theme]);

  useEffect(() => {
    const art = overview.current;
    if (!art) return;
    setOverviewWidth(art.clientWidth);
    const observer = new ResizeObserver(([entry]) => setOverviewWidth(entry.contentRect.width));
    observer.observe(art);
    return () => observer.disconnect();
  }, [hasDiagram]);

  function openDetail() {
    setZoom(1);
    dialog.current?.showModal();
    close.current?.focus();
    detail.current?.scrollTo(0, 0);
  }

  function fitDetail() {
    if (!detailDiagram || !detail.current) return;
    const { clientWidth, clientHeight } = detail.current;
    if (!clientWidth || !clientHeight) return;
    setZoom(Math.min(1, clientWidth / detailDiagram.width, clientHeight / detailDiagram.height));
    detail.current.scrollTo(0, 0);
  }

  return (
    <div className="hub-mermaid not-prose">
      {diagram && detailDiagram ? (
        <>
          <div className="hub-mermaid-actions">
            <button type="button" ref={opener} aria-haspopup="dialog" aria-controls={id}
              onClick={openDetail} className="hub-diagram-button">
              크게 보기
            </button>
          </div>
          <div className="hub-mermaid-overview" role="region" aria-label={label} tabIndex={0}
            aria-describedby={reducedOverview ? `${id}-overview-note` : undefined}>
            <div ref={overview} className="hub-mermaid-art" style={{ inlineSize: databaseReference ? '100%' : diagram.width }}
              dangerouslySetInnerHTML={{ __html: diagram.svg }} />
          </div>
          {reducedOverview && (
            <p id={`${id}-overview-note`} className="hub-mermaid-note">축소된 도식입니다. ‘크게 보기’로 원래 크기를 확인하세요.</p>
          )}
          <dialog id={id} ref={dialog} aria-labelledby={`${id}-title`} className="hub-mermaid-dialog"
            onClose={() => opener.current?.focus()}>
            <div className="hub-mermaid-actions">
              <h2 id={`${id}-title`}>{label}</h2>
              <div className="hub-mermaid-zoom">
                <button type="button" onClick={() => setZoom((scale) => Math.max(minZoom, scale / zoomStep))}
                  disabled={zoom <= minZoom} className="hub-diagram-button">축소</button>
                <button type="button" onClick={() => setZoom((scale) => Math.min(maxZoom, scale * zoomStep))}
                  disabled={zoom >= maxZoom} className="hub-diagram-button">확대</button>
                <button type="button" onClick={fitDetail} className="hub-diagram-button">화면에 맞춤</button>
              </div>
              <button type="button" ref={close} onClick={() => dialog.current?.close()} className="hub-diagram-button">
                닫기
              </button>
            </div>
            <div ref={detail} className="hub-mermaid-scroll" role="region" aria-label={label} tabIndex={0}>
              {/* An image keeps the same rendering in a separate SVG ID namespace. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img alt={label} src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(detailDiagram.svg)}`}
                style={{ inlineSize: detailDiagram.width * zoom, blockSize: detailDiagram.height * zoom }} />
            </div>
          </dialog>
        </>
      ) : (
        <p role="status" className="p-4 text-fd-muted-foreground">
          {result ? '도식을 표시할 수 없습니다.' : '도식을 불러오는 중입니다.'}
        </p>
      )}
      <noscript>
        <p className="p-4 text-fd-muted-foreground">도식을 보려면 자바스크립트를 켜 주세요.</p>
      </noscript>
    </div>
  );
}
