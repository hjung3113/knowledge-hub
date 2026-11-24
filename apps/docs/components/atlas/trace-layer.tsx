import type { z } from 'zod';
import type { traceLayer } from '@/lib/atlas-schema.mjs';
import { TokenChip } from './token-chip';

type Layer = z.infer<typeof traceLayer>;

const chips = {
  frontend: { label: '프런트엔드', shape: 'square' },
  api: { label: 'API', shape: 'diamond' },
  backend: { label: '백엔드', shape: 'circle' },
  database: { label: '데이터베이스', shape: 'cylinder' },
  external: { label: '외부 시스템', shape: 'arrow' },
  untraced: { label: '미추적', shape: 'dash' },
} satisfies Record<Layer, { label: string; shape: string }>;

export function TraceLayer({ layer }: { layer: Layer }) {
  return <TokenChip token={`trace-${layer}`} {...chips[layer]} />;
}
