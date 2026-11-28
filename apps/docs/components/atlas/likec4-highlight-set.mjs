/**
 * @typedef {{ kind: 'node' | 'edge', id: string }} HighlightTarget
 * @typedef {{ id: string, hidden?: boolean }} DiagramItem
 * @typedef {DiagramItem & { source: string, target: string }} DiagramEdge
 */

/**
 * @param {readonly DiagramItem[]} nodes
 * @param {readonly DiagramEdge[]} edges
 * @param {HighlightTarget} target
 */
export function connectedHighlight(nodes, edges, target) {
  const visibleNodes = new Set(nodes.filter((node) => !node.hidden).map((node) => node.id));
  if (target.kind === 'node' && !visibleNodes.has(target.id)) return null;

  /** @type {Set<string>} */
  const nodeIds = new Set(target.kind === 'node' ? [target.id] : []);
  /** @type {Set<string>} */
  const edgeIds = new Set();
  for (const edge of edges) {
    if (edge.hidden || !visibleNodes.has(edge.source) || !visibleNodes.has(edge.target)) continue;
    const matches = target.kind === 'edge'
      ? edge.id === target.id
      : edge.source === target.id || edge.target === target.id;
    if (!matches) continue;

    edgeIds.add(edge.id);
    nodeIds.add(edge.source);
    nodeIds.add(edge.target);
  }
  return nodeIds.size ? { nodeIds, edgeIds } : null;
}
