import type { z } from 'zod';
import type { revisionSchema } from '@/lib/atlas-schema.mjs';

type RevisionProps = z.infer<typeof revisionSchema>;

const pageStatusLabels = {
  draft: '초안',
  sample: '샘플',
  reviewed: '검토됨',
  verified: '검증됨',
} satisfies Record<RevisionProps['status'], string>;

export function Revision({ status, source_repository, source_revision, verified_at }: RevisionProps) {
  return (
    <dl className="hub-revision not-prose">
      <div>
        <dt>문서 상태</dt>
        <dd>{pageStatusLabels[status]}</dd>
      </div>
      {source_repository && source_revision ? (
        <>
          <div>
            <dt>출처 저장소</dt>
            <dd>{source_repository}</dd>
          </div>
          <div>
            <dt>커밋</dt>
            <dd>
              <a
                className="hub-link"
                href={`https://github.com/${source_repository}/commit/${source_revision}`}
                rel="noreferrer"
                title={source_revision}
              >
                {source_revision.slice(0, 7)}
              </a>
            </dd>
          </div>
          {verified_at ? (
            <div>
              <dt>검증일</dt>
              <dd><time dateTime={verified_at}>{verified_at}</time></dd>
            </div>
          ) : null}
        </>
      ) : null}
    </dl>
  );
}
