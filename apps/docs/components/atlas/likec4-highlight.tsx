'use client';

import { useDiagramSelector } from 'likec4/react';
import { useCallback, useState } from 'react';
import { connectedHighlight } from './likec4-highlight-set.mjs';

type Target = Parameters<typeof connectedHighlight>[2];

function targetAt(element: EventTarget | null): Target | null {
  if (!(element instanceof Element)) return null;
  const label = element.closest('.likec4-edge-label[data-edge-id]');
  const edge = element.closest('.react-flow__edge[data-id]');
  const edgeId = label?.getAttribute('data-edge-id') ?? edge?.getAttribute('data-id');
  if (edgeId) return { kind: 'edge', id: edgeId };
  const nodeId = element.closest('.react-flow__node[data-id]')?.getAttribute('data-id');
  return nodeId ? { kind: 'node', id: nodeId } : null;
}

function idSelectors(attribute: 'data-id' | 'data-edge-id', ids: ReadonlySet<string>) {
  return [...ids].map((id) => `[${attribute}=${CSS.escape(id)}]`).join(',');
}

// LikeC4 projects its diagram into a shadow root. Main document selectors
// cannot style the diagram's nodes, edges or portaled edge labels.
const diagramStyles = `
  .likec4-root :is(.react-flow__node,.react-flow__edge):has([data-likec4-dimmed]),
  .likec4-root .likec4-edge-label-container[data-likec4-dimmed] {
    opacity: var(--hub-likec4-context-opacity);
  }
  /* LikeC4 1.61.1 also opens relationship previews on a hover timer.
     Override the inline display style until an edge is selected. */
  .likec4-root:not(:has(.react-flow__edge.selected)) > .nowheel:has(.mantine-ScrollArea-root[data-autosize]) {
    display: none !important;
  }
  @media (prefers-reduced-motion: reduce) {
    .likec4-root :is(.react-flow__node,.react-flow__edge),
    .likec4-root .likec4-edge-label-container {
      transition: none !important;
    }
    .likec4-root [data-likec4-animated] * {
      animation-duration: 0s !important;
    }
  }
`;

export function ConnectionHighlight() {
  const [focus, setFocus] = useState<Target | null>(null);
  const [pointerFallback, setPointerFallback] = useState<Target | null>(null);
  const nodes = useDiagramSelector((snapshot) => snapshot.context.xynodes);
  const edges = useDiagramSelector((snapshot) => snapshot.context.xyedges);
  const focusedNode = useDiagramSelector((snapshot) => snapshot.context.focusedNode);

  // React Flow reports hover within the canvas, but misses entry directly
  // from outside the shadow root and hover on its portaled edge labels.
  const bindEvents = useCallback((style: HTMLStyleElement | null) => {
    const root = style?.getRootNode();
    if (!(root instanceof ShadowRoot)) return;

    const onFocusIn = (event: Event) => {
      const element = event.target;
      setFocus(element instanceof Element && element.matches(':focus-visible') ? targetAt(element) : null);
    };
    const clearFocus = () => setFocus(null);
    const onPointer = (event: Event) => {
      if (!(event instanceof PointerEvent) || event.pointerType === 'touch') return;
      const entering = event.type === 'pointerover';
      const next = entering ? event.target : event.relatedTarget;
      const previous = entering ? event.relatedTarget : event.target;
      const target = targetAt(next);
      const from = targetAt(previous);
      if (target?.id === from?.id && target?.kind === from?.kind) return;

      const crossedRoot = !(previous instanceof Node) || previous.getRootNode() !== root;
      const edgeLabel = next instanceof Element && next.closest('.likec4-edge-label');
      setPointerFallback(crossedRoot || edgeLabel ? target : null);
    };
    root.addEventListener('focusin', onFocusIn);
    root.addEventListener('focusout', clearFocus);
    root.addEventListener('pointerover', onPointer);
    root.addEventListener('pointerout', onPointer);
    return () => {
      root.removeEventListener('focusin', onFocusIn);
      root.removeEventListener('focusout', clearFocus);
      root.removeEventListener('pointerover', onPointer);
      root.removeEventListener('pointerout', onPointer);
    };
  }, []);

  const hoveredEdge = edges.find((edge) => !edge.hidden && edge.data.hovered);
  const hoveredNode = nodes.find((node) => !node.hidden && node.data.hovered);
  const target = focus ?? pointerFallback
    ?? (hoveredEdge && { kind: 'edge' as const, id: hoveredEdge.id })
    ?? (hoveredNode && { kind: 'node' as const, id: hoveredNode.id });
  const highlight = !focusedNode && target ? connectedHighlight(nodes, edges, target) : null;
  if (!highlight) return <style ref={bindEvents} data-hub-likec4-highlight>{diagramStyles}</style>;

  const activeNodes = idSelectors('data-id', highlight.nodeIds);
  const activeEdges = idSelectors('data-id', highlight.edgeIds);
  const activeLabels = idSelectors('data-edge-id', highlight.edgeIds);
  const connectionStyles = `
    .likec4-root .react-flow__node[data-id]:not(${activeNodes}),
    .likec4-root .react-flow__edge[data-id]${activeEdges ? `:not(${activeEdges})` : ''},
    .likec4-root .likec4-edge-label-container:has(.likec4-edge-label[data-edge-id]${activeLabels ? `:not(${activeLabels})` : ''}) {
      filter: saturate(0.2);
      opacity: var(--hub-likec4-context-opacity);
    }
    ${activeEdges ? `
    .likec4-root .react-flow__edge:is(${activeEdges}) .likec4-edge-container {
      --xy-edge-stroke-width: 4;
      --xy-edge-stroke: var(--likec4-palette-relation-stroke-selected);
    }
    ` : ''}
  `;

  return <style ref={bindEvents} data-hub-likec4-highlight>{diagramStyles + connectionStyles}</style>;
}
