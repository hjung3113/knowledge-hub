import { getStorybookEntries } from '@/lib/component-snapshots';
import { SourceRef } from './source-ref';

export function StoryList({ title }: { title: string }) {
  const { snapshot, docs, stories } = getStorybookEntries(title);

  return (
    <section className="hub-snapshot-card not-prose" aria-label={`${title} Storybook 목록`}>
      <div className="hub-snapshot-header">
        <div className="hub-snapshot-title-row">
          <strong className="hub-snapshot-title">{title}</strong>
        </div>
        <span className="hub-snapshot-count">
          문서 {docs.length} · 스토리 {stories.length} · 기준{' '}
          <code className="hub-code" title={snapshot.revision}>{snapshot.revision.slice(0, 7)}</code>
        </span>
      </div>

      <div className="hub-story-groups">
        {docs.length > 0 ? (
          <div className="hub-story-group">
            <div className="hub-story-group-label">Docs 페이지</div>
            <ul className="hub-story-items">
              {docs.map((entry) => (
                <li key={entry.id}>
                  <SourceRef kind="storybook" storyId={entry.id} rev={snapshot.revision} status="verified" />
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {stories.length > 0 ? (
          <div className="hub-story-group">
            <div className="hub-story-group-label">스토리 목록</div>
            <ul className="hub-story-items">
              {stories.map((entry) => (
                <li key={entry.id}>
                  <SourceRef kind="storybook" storyId={entry.id} rev={snapshot.revision} status="verified" />
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </section>
  );
}
