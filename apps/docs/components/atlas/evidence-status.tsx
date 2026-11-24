import type { z } from 'zod';
import type { evidenceStatus } from '@/lib/atlas-schema.mjs';
import { TokenChip } from './token-chip';

export type EvidenceState = z.infer<typeof evidenceStatus>;

const badges = {
  verified: { label: '검증됨', shape: 'check' },
  inferred: { label: '추론', shape: 'triangle' },
  unknown: { label: '미확인', shape: 'ring' },
  blocked: { label: '차단됨', shape: 'cross' },
} satisfies Record<EvidenceState, { label: string; shape: string }>;

export function EvidenceStatus({ status }: { status: EvidenceState }) {
  return <TokenChip token={`evidence-${status}`} {...badges[status]} />;
}
