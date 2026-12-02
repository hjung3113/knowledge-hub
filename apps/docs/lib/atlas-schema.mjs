import { z } from 'zod';
import { handbookAttributes } from './handbook-schema.mjs';

export const evidenceStatus = z.enum(['verified', 'inferred', 'unknown', 'blocked']);
export const traceLayer = z.enum(['frontend', 'api', 'backend', 'database', 'external', 'untraced']);
const pageStatus = z.enum(['draft', 'sample', 'reviewed', 'verified']);
const repository = z.string().regex(/^[a-z\d-]+\/(?!\.{1,2}$)[a-z\d._-]+$/i, 'Expected owner/name');
const revision = z.string().regex(/^[a-f\d]{40}$/i, 'Expected a full 40-hex SHA');
const verifiedDate = z.iso.date().refine((value) => !value.startsWith('0000-'), 'Year must be 0001 or later');

const gitPath = z.string().refine((value) =>
  !/[\x00-\x1f\x7f]/.test(value) && value.split('/').every((segment) => segment && segment !== '.' && segment !== '..'),
'Expected a repository-relative file path');
const lineRange = z.string().refine((value) => {
  const match = /^L([1-9]\d*)(?:-L([1-9]\d*))?$/.exec(value);
  return match !== null && (!match[2] || BigInt(match[1]) <= BigInt(match[2]));
}, 'Expected L24 or an ordered range such as L24-L41');
const githubUrl = z.string().regex(/^https:\/\/github\.com\/[^\s\\\x00-\x1f\x7f]+$/, 'Expected an https://github.com/ URL');
const status = evidenceStatus.optional();

export const provenanceFields = {
  status: pageStatus,
  source_repository: repository.optional(),
  source_revision: revision.optional(),
  verified_at: verifiedDate.optional(),
};

export function checkProvenance(page, ctx) {
  if (page.status === 'verified') {
    for (const field of ['source_repository', 'source_revision', 'verified_at']) {
      if (page[field] === undefined) {
        ctx.addIssue({ code: 'custom', path: [field], message: 'Required when status is verified' });
      }
    }
  } else if (page.source_revision && !page.source_repository) {
    ctx.addIssue({ code: 'custom', path: ['source_repository'], message: 'Required with source_revision' });
  }
  if ((page.status === 'draft' || page.status === 'sample') && page.verified_at !== undefined) {
    ctx.addIssue({ code: 'custom', path: ['verified_at'], message: 'Forbidden when status is draft or sample' });
  }
}

export const revisionSchema = z.strictObject(provenanceFields).superRefine(checkProvenance);

export const sourceRefSchema = z.discriminatedUnion('kind', [
  z.strictObject({ kind: z.literal('git'), repo: repository, rev: revision, path: gitPath, lines: lineRange.optional(), status }),
  z.strictObject({
    kind: z.literal('storybook'),
    storyId: z.string().regex(/^[^\s/?#\\\x00-\x1f\x7f]+$/, 'Expected a Story ID'),
    rev: revision,
    batchRev: revision.optional(),
    status,
  }),
  z.strictObject({ kind: z.literal('document'), url: githubUrl, label: z.string().trim().min(1).optional(), status }),
]);

export const atlasAttributes = new Map([
  ['EvidenceStatus', z.strictObject({ status: evidenceStatus })],
  ['LikeC4', z.strictObject({
    label: z.string().trim().min(1),
    model: z.enum(['sample', 'platform']).optional(),
    viewId: z.string().trim().min(1),
    frame: z.enum(['tall', 'dense']).optional(),
    interaction: z.enum(['focus', 'browser']).optional(),
  })],
  ['PropsTable', z.strictObject({ component: z.string().trim().min(1) })],
  ['SourceRef', sourceRefSchema],
  ['StoryList', z.strictObject({ title: z.string().trim().min(1) })],
  ['TraceLayer', z.strictObject({ layer: traceLayer })],
  ...handbookAttributes,
]);

// These renderers have no slot for authored children.
export const mdxLeafTags = new Set([
  'EvidenceStatus', 'Mark', 'Mermaid', 'PropsTable', 'SourceRef', 'StoryList', 'TraceLayer', 'img',
]);
