'use client';

import { useDiagramSelector } from 'likec4/react';
import { useCallback, useEffect, useState } from 'react';
import { connectedHighlight } from './likec4-highlight-set.mjs';

type Target = Parameters<typeof connectedHighlight>[2];

// LikeC4 1.61.1 and its bundled React Flow and Mantine render these
// inside the shadow root. Recheck them with the browser smoke test on upgrade.
const selectors = {
  diagram: '.likec4-root.likec4-static-view',
  node: '.react-flow__node',
  edge: '.react-flow__edge',
  selectedEdge: '.react-flow__edge.selected',
  edgeDrawing: '.likec4-edge-container',
  edgeLabel: '.likec4-edge-label',
  labelContainer: '.likec4-edge-label-container',
  labelTechnology: '.likec4-edge-label__technology',
  dimmed: '[data-likec4-dimmed]',
  animated: '[data-likec4-animated]',
  preview: '.nowheel:has(.mantine-ScrollArea-root[data-autosize])',
  light: '[data-mantine-color-scheme="light"]',
};

function targetAt(diagram: Element, element: EventTarget | null): Target | null {
  if (!(element instanceof Element) || !diagram.contains(element)) return null;
  const label = element.closest(selectors.edgeLabel);
  const edge = element.closest(selectors.edge);
  const edgeId = label?.getAttribute('data-edge-id') ?? edge?.getAttribute('data-id');
  if (edgeId) return { kind: 'edge', id: edgeId };
  const nodeId = element.closest(selectors.node)?.getAttribute('data-id');
  return nodeId ? { kind: 'node', id: nodeId } : null;
}

function idSelectors(ids: ReadonlySet<string>) {
  return [...ids].map((id) => `[data-id=${CSS.escape(id)}]`).join(',');
}

const { diagram, node, edge, edgeDrawing, edgeLabel, labelContainer, labelTechnology, dimmed, animated, selectedEdge, preview, light } = selectors;
const graphItems = `:is(${node},${edge})`;
const diagramStyles = `
  ${diagram} ${graphItems}:has(${dimmed}) {
    opacity: var(--hub-likec4-context-opacity);
  }
  ${diagram} ${labelContainer} {
    filter: none;
  }
  ${diagram} ${labelContainer}, ${diagram} ${labelTechnology} {
    opacity: 1;
  }
  ${diagram} ${edgeLabel} {
    color: #e2e8f0;
    background-color: #253245;
  }
  ${light} ${diagram} ${edgeLabel} {
    color: #243247;
    background-color: #f1f5f9;
  }
  /* The pin shares the 800 ms preview with selected relationship details. */
  ${diagram}:not(:has(${selectedEdge})) > ${preview} {
    visibility: hidden !important;
    pointer-events: none !important;
  }
  @media (prefers-reduced-motion: reduce) {
    ${diagram} :is(${node},${edge},${labelContainer}) {
      transition: none !important;
    }
    ${diagram} ${animated} * {
      animation-duration: 0s !important;
    }
  }
`;

export function ConnectionHighlight({ stationaryFocus }: { stationaryFocus: boolean }) {
  const [focus, setFocus] = useState<Target | null>(null);
  const [hover, setHover] = useState<Target | null>(null);
  const [latest, setLatest] = useState<'focus' | 'hover'>('focus');
  const [pinned, setPinned] = useState<Target | null>(null);
  const nodes = useDiagramSelector((snapshot) => snapshot.context.xynodes);
  const edges = useDiagramSelector((snapshot) => snapshot.context.xyedges);
  const focusedNode = useDiagramSelector((snapshot) => snapshot.context.focusedNode);

  useEffect(() => {
    if (!stationaryFocus || !pinned) return;
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setPinned(null);
    };
    window.addEventListener('keydown', onEscape, true);
    return () => window.removeEventListener('keydown', onEscape, true);
  }, [pinned, stationaryFocus]);

  const bindEvents = useCallback((style: HTMLStyleElement | null) => {
    const root = style?.getRootNode();
    const canvas = style?.closest(selectors.diagram);
    if (!(root instanceof ShadowRoot) || !canvas) return;

    const onFocusIn = (event: Event) => {
      const element = event.target;
      const target = element instanceof Element && element.matches(':focus-visible') ? targetAt(canvas, element) : null;
      setFocus(target);
      if (target) setLatest('focus');
    };
    const clearFocus = () => setFocus(null);
    const onPointer = (event: Event) => {
      if (!(event instanceof PointerEvent) || event.pointerType === 'touch') return;
      const entering = event.type === 'pointerover';
      const target = targetAt(canvas, entering ? event.target : event.relatedTarget);
      const previous = targetAt(canvas, entering ? event.relatedTarget : event.target);
      if (target?.id === previous?.id && target?.kind === previous?.kind) return;

      setHover(target);
      if (target) setLatest('hover');
    };
    const pinWithoutMoving = (event: Event) => {
      const target = targetAt(canvas, event.target);
      if (target?.kind !== 'node') return;

      // The native focus action always fits and restores with a D3 transition.
      setPinned((current) => current?.id === target.id ? null : target);
    };
    const onPinKey = (event: Event) => {
      if (!(event instanceof KeyboardEvent) || event.key.toLowerCase() !== 'p' || event.repeat || event.isComposing ||
        event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.target instanceof Element && event.target.matches(selectors.node)) {
        pinWithoutMoving(event);
      }
    };
    root.addEventListener('focusin', onFocusIn);
    root.addEventListener('focusout', clearFocus);
    root.addEventListener('pointerover', onPointer);
    root.addEventListener('pointerout', onPointer);
    if (stationaryFocus) {
      root.addEventListener('dblclick', pinWithoutMoving, true);
      root.addEventListener('keydown', onPinKey, true);
    }
    return () => {
      root.removeEventListener('focusin', onFocusIn);
      root.removeEventListener('focusout', clearFocus);
      root.removeEventListener('pointerover', onPointer);
      root.removeEventListener('pointerout', onPointer);
      root.removeEventListener('dblclick', pinWithoutMoving, true);
      root.removeEventListener('keydown', onPinKey, true);
    };
  }, [stationaryFocus]);

  const target = (stationaryFocus ? pinned : null) ?? (latest === 'hover' ? hover ?? focus : focus ?? hover);
  const highlight = !focusedNode && target ? connectedHighlight(nodes, edges, target) : null;
  if (!highlight) return <style ref={bindEvents} data-hub-likec4-highlight>{diagramStyles}</style>;

  const activeNodes = idSelectors(highlight.nodeIds);
  const activeEdges = idSelectors(highlight.edgeIds);
  const connectionStyles = `
    ${diagram} ${node}[data-id]:not(${activeNodes}),
    ${diagram} ${edge}[data-id]${activeEdges ? `:not(${activeEdges})` : ''} {
      filter: saturate(0.2);
      opacity: var(--hub-likec4-context-opacity);
    }
    ${activeEdges ? `
    ${diagram} ${edge}:is(${activeEdges}) ${edgeDrawing} {
      --xy-edge-stroke-width: 4;
      --xy-edge-stroke: var(--likec4-palette-relation-stroke-selected);
    }
    ` : ''}
  `;

  return <style ref={bindEvents} data-hub-likec4-highlight>{diagramStyles + connectionStyles}</style>;
}
