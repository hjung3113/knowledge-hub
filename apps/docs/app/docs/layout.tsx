import type { Node } from 'fumadocs-core/page-tree';
import { DocsLayout } from 'fumadocs-ui/layouts/docs';
import type { ReactNode } from 'react';
import { source } from '@/lib/source';
import { baseOptions } from '@/lib/layout.shared';

function withSidebarLabels(nodes: Node[]): Node[] {
  return nodes.map((node) => {
    const name = typeof node.name === 'string'
      ? <span className="hub-sidebar-label" title={node.name}>{node.name}</span>
      : node.name;
    if (node.type === 'folder') return { ...node, name, children: withSidebarLabels(node.children) };
    return { ...node, name };
  });
}

const tree = { ...source.pageTree, children: withSidebarLabels(source.pageTree.children) };

export default function DocsRootLayout({ children }: { children: ReactNode }) {
  return (
    <DocsLayout tree={tree} {...baseOptions()}>
      {children}
    </DocsLayout>
  );
}

