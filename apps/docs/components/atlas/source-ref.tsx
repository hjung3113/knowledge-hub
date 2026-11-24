import { Fragment } from 'react';
import type { z } from 'zod';
import type { sourceRefSchema } from '@/lib/atlas-schema.mjs';
import { EvidenceStatus } from './evidence-status';

type SourceRefProps = z.infer<typeof sourceRefSchema>;

export function sourceLink(source: SourceRefProps) {
  switch (source.kind) {
    case 'git': {
      const { repo, rev, path, lines } = source;
      const encodedPath = path.split('/').map(encodeURIComponent).join('/');
      return {
        href: `https://github.com/${repo}/blob/${rev}/${encodedPath}${lines ? `#${lines}` : ''}`,
        label: lines ? `${path}#${lines}` : path,
        revisionLabel: rev.slice(0, 7),
        title: `${repo}/${path}${lines ? `#${lines}` : ''} · ${rev}`,
      };
    }
    case 'storybook': {
      const { storyId, rev } = source;
      const view = storyId.endsWith('--docs') ? 'docs' : 'story';
      return {
        href: `https://hjung3113.github.io/analytics-platform/storybook/?path=/${view}/${encodeURIComponent(storyId)}`,
        label: storyId,
        revisionLabel: `검증 기준 ${rev.slice(0, 7)}`,
        title: `${storyId} · 검증 기준 ${rev}`,
      };
    }
    case 'document':
      return { href: source.url, label: source.label ?? source.url, title: source.url };
  }
}

export function SourceRef(source: SourceRefProps) {
  const { href, label, revisionLabel, title } = sourceLink(source);

  return (
    <span className="hub-source not-prose">
      <a className="hub-source-link hub-link" href={href} rel="noreferrer" title={title}>
        <span className="hub-source-label">
          {label.split('/').map((segment, index) => (
            <Fragment key={index}>{index > 0 ? <>/<wbr /></> : null}{segment}</Fragment>
          ))}
        </span>
        {revisionLabel ? <span>{revisionLabel}</span> : null}
      </a>
      {source.status ? <EvidenceStatus status={source.status} /> : null}
      {source.kind === 'storybook' && source.batchRev && source.batchRev !== source.rev
        ? <span className="hub-snapshot-count" title={source.batchRev}>배치 {source.batchRev.slice(0, 7)}에서 재검증하지 않음</span>
        : null}
    </span>
  );
}
