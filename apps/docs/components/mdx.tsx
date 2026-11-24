import defaultMdxComponents from 'fumadocs-ui/mdx';
import type { MDXComponents } from 'mdx/types';
import { ContentTable } from './atlas/content-table';
import { LikeC4 } from './atlas/likec4';
import { Mermaid } from './atlas/mermaid';
import { EvidenceStatus } from './atlas/evidence-status';
import { PropsTable } from './atlas/props-table';
import { Revision } from './atlas/revision';
import { SourceRef } from './atlas/source-ref';
import { StoryList } from './atlas/story-list';
import { TraceLayer } from './atlas/trace-layer';

export function getMDXComponents(components?: MDXComponents) {
  return {
    ...defaultMdxComponents,
    table: ContentTable,
    LikeC4,
    Mermaid,
    EvidenceStatus,
    PropsTable,
    Revision,
    SourceRef,
    StoryList,
    TraceLayer,
    ...components,
  } satisfies MDXComponents;
}

export const useMDXComponents = getMDXComponents;

declare global {
  type MDXProvidedComponents = ReturnType<typeof getMDXComponents>;
}

