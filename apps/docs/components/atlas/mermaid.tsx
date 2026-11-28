'use client';

import { useEffect, useId, useRef, useState } from 'react';
import { erOverview } from '@/lib/er-overview.mjs';
import { databaseErFontSize, databaseErMinScale, fitDiagram } from '@/lib/mermaid-sizing.mjs';
import { useDiagramTheme } from './use-diagram-theme';

const palettes = {
  light: { text: '#18181b', surface: '#f4f4f5', muted: '#e4e4e7', line: '#52525b', accent: '#dbeafe', accentLine: '#1d4ed8' },
  dark: { text: '#f4f4f5', surface: '#27272a', muted: '#3f3f46', line: '#a1a1aa', accent: '#1e3a5f', accentLine: '#93c5fd' },
};

const accentShape = ':is(rect, circle, ellipse, polygon)';
// Mermaid only accepts themeCSS in site configuration. Keep these rules the
// same for every initialize call so concurrent diagram renders can share them.
const themeCss = `
  .edgeLabel, .edgeLabels .edgeLabel .label, .messageText { font-size: 12px; }
  .node, .node *, .cluster rect, .actor { filter: none; }
  .node :is(rect, circle, ellipse, polygon), .cluster rect, .actor { stroke-width: 1px; }
  .node.atlas-accent ${accentShape} { fill: ${palettes.light.accent}; stroke: ${palettes.light.accentLine}; }
  :is(svg[id*="-dark-"] .node.atlas-accent) ${accentShape} { fill: ${palettes.dark.accent}; stroke: ${palettes.dark.accentLine}; }
  /* Only database ERDs enable HTML labels. Cover the label before and after layout. */
  .edgeLabels foreignObject > div {
    font-size: ${databaseErFontSize}px;
    max-width: none !important;
    white-space: nowrap !important;
  }
  .edgeLabels foreignObject .edgeLabel { font-size: ${databaseErFontSize}px; }
`;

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

function readDiagram(svg: string, isEr: boolean): Diagram {
  // Mermaid emits HTML syntax such as <br> inside ER foreignObjects. Parse
  // in an inert template so XMLSerializer can produce a valid SVG image.
  const template = document.createElement('template');
  template.innerHTML = svg;
  const root = template.content.firstElementChild;
  const [, , width, height] = root?.getAttribute('viewBox')?.trim().split(/[\s,]+/).map(Number) ?? [];
  if (root?.localName !== 'svg' || !Number.isFinite(width) || width <= 0 || !Number.isFinite(height) || height <= 0) {
    throw new Error('Mermaid returned an SVG without a usable viewBox');
  }
  if (isEr) {
    // Mermaid 12.3 hardcodes basis curves for ER relationships. Its emitted
    // route points already account for the node intersections and edge labels.
    const paths = root.querySelectorAll('path.relationshipLine[data-points]');
    for (const path of paths) {
      const points: { x: number; y: number }[] = JSON.parse(atob(path.getAttribute('data-points') ?? ''));
      path.setAttribute('d', `M${points.map(({ x, y }) => `${x},${y}`).join('L')}`);
    }
    const htmlLabels = root.querySelectorAll('foreignObject');
    for (const label of htmlLabels) {
      // The HTML parser treats explicit XHTML xmlns as an ordinary attribute.
      // Let the serializer declare the parsed namespace once.
      for (const element of label.querySelectorAll('[xmlns]')) {
        if (element.getAttribute('xmlns') === element.namespaceURI) element.removeAttribute('xmlns');
      }
    }
    if (paths.length || htmlLabels.length) svg = new XMLSerializer().serializeToString(root);
  }
  return { svg, width, height };
}

function renderSource(chart: string, theme: keyof typeof palettes, compactEr = false, erLayout: DatabaseErLayout = 'standard') {
  const { text, surface, muted, line } = palettes[theme];
  const databaseReference = /^\s*%% atlas: db-reference\s*$/m.test(chart);
  const databaseEr = databaseReference && /^erDiagram$/m.test(chart);
  const fontSize = databaseEr ? databaseErFontSize : 14;
  const variables = {
    darkMode: theme === 'dark',
    fontSize: `${fontSize}px`, dropShadow: 'none', strokeWidth: 1,
    primaryColor: surface, primaryTextColor: text, primaryBorderColor: line,
    secondaryColor: muted, secondaryTextColor: text,
    tertiaryColor: muted, tertiaryTextColor: text,
    mainBkg: surface, textColor: text, nodeTextColor: text, nodeBorder: line, lineColor: line,
    actorBkg: surface, actorTextColor: text, actorBorder: line, actorLineColor: line,
    signalTextColor: text, signalColor: line,
    labelBoxBkgColor: muted, labelBoxBorderColor: line, labelTextColor: text, loopTextColor: text,
    noteBkgColor: muted, noteTextColor: text, noteBorderColor: line,
    edgeLabelBackground: muted, erEdgeLabelBackground: muted,
  };
  const erSelfReference = /^\s*%% atlas: er-self-reference\s*$/m.test(chart);
  const roomy = erLayout === 'roomy';
  const erRankSpacing = erSelfReference ? (roomy ? 92 : 16) : (roomy ? 132 : 52);
  const erPadding = erLayout === 'compact' ? 12 : 24;
  // Older database references emit explicit breaks inside long identifiers.
  // Keep intentional breaks between complete columns in composite keys.
  const unwrapped = databaseEr ? chart.replace(/([^,])<br\s*\/?>/gi, '$1') : chart;
  const source = erLayout === 'vertical' ? unwrapped.replace(/^\s*direction LR$/m, '    direction TB') : unwrapped;
  const wrappingWidth = /^\s*%% atlas: nowrap-labels\s*$/m.test(chart) ? 360 : 260;
  // Keep the palette and sizing with each render when multiple diagrams update together.
  return [
    '---', 'config:', '  theme: base',
    `  themeVariables: ${JSON.stringify(variables)}`,
    `  htmlLabels: ${databaseEr}`,
    '  layout: dagre',
    databaseReference
      ? // A generous wrap width keeps table aliases on one line.
        '  flowchart: { useMaxWidth: false, curve: linear, nodeSpacing: 16, rankSpacing: 64, padding: 12, diagramPadding: 16, wrappingWidth: 600 }'
      : `  flowchart: { useMaxWidth: false, curve: linear, nodeSpacing: 60, rankSpacing: 72, padding: 16, diagramPadding: 16, wrappingWidth: ${wrappingWidth} }`,
    '  sequence: { useMaxWidth: false, actorFontSize: 14, messageFontSize: 12, noteFontSize: 14, actorMargin: 72, messageMargin: 48, boxMargin: 16, boxTextMargin: 8, noteMargin: 16, diagramMarginY: 16 }',
    '  state: { padding: 8, nodeSpacing: 48, rankSpacing: 48 }',
    ...(compactEr
      ? [
        '  er: { useMaxWidth: false, diagramPadding: 24, nodeSpacing: 44, rankSpacing: 68, entityPadding: 16, minEntityWidth: 0 }',
      ]
      : databaseReference
        ? [`  er: { useMaxWidth: false, diagramPadding: ${erPadding}, nodeSpacing: 20, rankSpacing: ${erRankSpacing}, entityPadding: 8, minEntityWidth: 96, minEntityHeight: 40 }`]
        : ['  er: { useMaxWidth: false, diagramPadding: 24, nodeSpacing: 120, rankSpacing: 84, entityPadding: 16 }']),
    '---', source,
  ].join('\n');
}

export function Mermaid({ chart }: { chart: string }) {
  const id = `mermaid-${useId().replace(/[^\w-]/g, '')}`;
  const label = chart.match(/^\s*accTitle\s*:\s*(.+)$/m)?.[1].trim() ?? 'Mermaid 도식';
  const databaseReference = /^\s*%% atlas: db-reference\s*$/m.test(chart);
  const isEr = /^erDiagram$/m.test(chart);
  const databaseEr = databaseReference && isEr;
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
          themeCSS: themeCss,
        });
        const inlineChart = erOverview(chart);
        const renderInline = async (layout: DatabaseErLayout = 'standard') => {
          const { svg } = await mermaid.render(`${id}-${theme}-${layout}`, renderSource(inlineChart ?? chart, theme, Boolean(inlineChart), layout));
          return readDiagram(svg, isEr);
        };
        let inline = await renderInline();
        if (databaseEr && !databaseErFit(inline)) {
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
          ? readDiagram((await mermaid.render(`${id}-${theme}-detail`, renderSource(chart, theme))).svg, isEr)
          : inline;
        if (active) setResult({ inline, detail });
      } catch {
        if (active) setResult({ error: true });
      }
    }

    void render();
    return () => { active = false; };
  }, [chart, databaseEr, id, isEr, theme]);

  useEffect(() => {
    const art = overview.current;
    if (!art) return;
    setOverviewWidth(art.clientWidth);
    const observer = new ResizeObserver(([entry]) => setOverviewWidth(entry.contentRect.width));
    observer.observe(art);
    return () => observer.disconnect();
  }, [hasDiagram]);

  function openDetail() {
    dialog.current?.showModal();
    fitDetail();
    close.current?.focus();
  }

  function fitDetail() {
    if (!detailDiagram || !detail.current) return;
    // Measure the box before scrollbars so fitting after zooming gives the same result as opening.
    setZoom(fitDiagram(detailDiagram, detail.current.getBoundingClientRect()));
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
          <div className={databaseEr ? 'hub-mermaid-overview hub-mermaid-overview-er' : 'hub-mermaid-overview'}
            role="region" aria-label={label} tabIndex={0}
            aria-describedby={reducedOverview ? `${id}-overview-note` : undefined}>
            <div ref={overview} className="hub-mermaid-art"
              style={{
                inlineSize: databaseReference && !databaseEr ? '100%' : diagram.width,
                minInlineSize: databaseEr ? Math.ceil(diagram.width * databaseErMinScale) : undefined,
              }}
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
