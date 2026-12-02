import { pageSchema } from 'fumadocs-core/source/schema';
import { z } from 'zod';
import { checkProvenance, provenanceFields } from './atlas-schema.mjs';

export const frontmatterSchema = pageSchema.extend({
  ...provenanceFields,
  _openapi: z.never().optional(),
  title: z.string().trim().min(1),
  feature_bundle: z.string().regex(/^[a-z0-9]+(?:[-_][a-z0-9]+)*(?![\s\S])/, 'Expected a lowercase feature slug').optional(),
}).superRefine((page, ctx) => {
  checkProvenance(page, ctx);
  if (page.feature_bundle && !page.source_revision) {
    ctx.addIssue({ code: 'custom', path: ['source_revision'], message: 'Required with feature_bundle' });
  }
});
