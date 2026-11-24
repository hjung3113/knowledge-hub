import defaultMdxComponents from 'fumadocs-ui/mdx';
import type { MDXComponents } from 'mdx/types';
import { LikeC4 } from './atlas/likec4';
import { Mermaid } from './atlas/mermaid';
import { EvidenceStatus } from './atlas/evidence-status';
import { Revision } from './atlas/revision';
import { SourceRef } from './atlas/source-ref';
import { TraceLayer } from './atlas/trace-layer';

export function getMDXComponents(components?: MDXComponents) {
  return {
    ...defaultMdxComponents,
    LikeC4,
    Mermaid,
    EvidenceStatus,
    Revision,
    SourceRef,
    TraceLayer,
    ...components,
  } satisfies MDXComponents;
}

export const useMDXComponents = getMDXComponents;

declare global {
  type MDXProvidedComponents = ReturnType<typeof getMDXComponents>;
}

