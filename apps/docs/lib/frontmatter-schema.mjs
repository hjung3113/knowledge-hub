import { pageSchema } from 'fumadocs-core/source/schema';
import { z } from 'zod';
import { checkProvenance, provenanceFields } from './atlas-schema.mjs';

export const frontmatterSchema = pageSchema.extend({
  ...provenanceFields,
  title: z.string().trim().min(1),
}).superRefine(checkProvenance);
