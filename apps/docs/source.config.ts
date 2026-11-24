import { pageSchema } from 'fumadocs-core/source/schema';
import { defineDocs } from 'fumadocs-mdx/config';
import { z } from 'zod';

const schema = pageSchema.extend({
  title: z.string().trim().min(1),
  status: z.enum(['draft', 'sample', 'reviewed', 'verified']),
  source_repository: z.string().trim().min(1).optional(),
  source_revision: z.string().regex(/^[a-fA-F0-9]{40}$/).optional(),
  verified_at: z.iso.date().refine((value) => !value.startsWith('0000-'), 'Year must be 0001 or later').optional(),
}).superRefine((page, ctx) => {
  if (page.status === 'verified') {
    for (const field of ['source_repository', 'source_revision', 'verified_at'] as const) {
      if (page[field] === undefined) {
        ctx.addIssue({ code: 'custom', path: [field], message: 'Required when status is verified' });
      }
    }
  }
  if ((page.status === 'draft' || page.status === 'sample') && page.verified_at !== undefined) {
    ctx.addIssue({ code: 'custom', path: ['verified_at'], message: 'Forbidden when status is draft or sample' });
  }
});

export const docs = defineDocs({
  dir: 'content/docs',
  docs: { schema },
});
