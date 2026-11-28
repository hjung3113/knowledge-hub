import assert from 'node:assert/strict';
import test from 'node:test';
import { connectedHighlight } from '../components/atlas/likec4-highlight-set.mjs';

const nodes = ['api', 'handler', 'service', 'store', 'unrelated'].map((id) => ({ id }));
const edges = [
  { id: 'calls-handler', source: 'api', target: 'handler' },
  { id: 'calls-service', source: 'handler', target: 'service' },
  { id: 'calls-store', source: 'service', target: 'store' },
];

test('node highlight includes incoming and outgoing neighbors one hop away', () => {
  assert.deepEqual(connectedHighlight(nodes, edges, { kind: 'node', id: 'handler' }), {
    nodeIds: new Set(['api', 'handler', 'service']),
    edgeIds: new Set(['calls-handler', 'calls-service']),
  });
});

test('edge highlight includes only the edge and its endpoints', () => {
  assert.deepEqual(connectedHighlight(nodes, edges, { kind: 'edge', id: 'calls-service' }), {
    nodeIds: new Set(['handler', 'service']),
    edgeIds: new Set(['calls-service']),
  });
});

test('node highlight keeps an isolated node and ignores hidden relationships and endpoints', () => {
  const visibleNodes = nodes.map((node) => ({ ...node, hidden: node.id === 'service' }));
  const visibleEdges = edges.map((edge) => ({ ...edge, hidden: edge.id === 'calls-handler' }));
  assert.deepEqual(connectedHighlight(visibleNodes, visibleEdges, { kind: 'node', id: 'handler' }), {
    nodeIds: new Set(['handler']),
    edgeIds: new Set(),
  });
  assert.equal(connectedHighlight(visibleNodes, visibleEdges, { kind: 'edge', id: 'calls-service' }), null);
  assert.equal(connectedHighlight(visibleNodes, visibleEdges, { kind: 'node', id: 'service' }), null);
  assert.equal(connectedHighlight(visibleNodes, visibleEdges, { kind: 'node', id: 'missing' }), null);
});
