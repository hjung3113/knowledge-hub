import { useId } from 'react';
import { getComponentProps } from '@/lib/component-snapshots';
import { SourceRef, sourceLink } from './source-ref';

const columns = ['이름', '필수', '타입', '기본값', '설명'];

const variantStatus = {
  required: '필수',
  optional: '선택',
  forbidden: '사용 불가',
};

export function PropsTable({ component }: { component: string }) {
  const { snapshot, component: meta, props } = getComponentProps(component);
  const id = useId();
  // Below 1024px the rows become cards and the header row is only visually hidden. Explicit table roles and
  // `headers` keep each cell tied to its column header; the visible card label is hidden from assistive tech.
  const cell = (index: number, className?: string) => ({
    role: 'cell',
    headers: `${id}-${index}`,
    className,
  });
  const label = (index: number) => (
    <span className="hub-props-label" aria-hidden="true">{columns[index]}</span>
  );

  return (
    <section className="hub-snapshot-card not-prose" aria-label={`${meta.name} Props`}>
      <div className="hub-snapshot-header">
        <div className="hub-snapshot-title-row">
          <strong className="hub-snapshot-title">{meta.name}</strong>
          <code className="hub-code">{meta.package}</code>
          <code className="hub-code">{meta.props_type}</code>
        </div>
        <span className="hub-snapshot-count">선언된 Prop {props.length}개</span>
      </div>

      <table className="hub-props-table" role="table">
        <thead role="rowgroup">
          <tr role="row">
            {columns.map((column, index) => (
              <th key={column} id={`${id}-${index}`} role="columnheader" scope="col">{column}</th>
            ))}
          </tr>
        </thead>
        <tbody role="rowgroup">
          {props.map((prop) => (
            <tr key={prop.prop} role="row">
              <td {...cell(0, 'hub-props-name')}>
                {label(0)}
                <code className="hub-code">{prop.prop}</code>
              </td>
              <td {...cell(1)}>
                {label(1)}
                {prop.variants ? (
                  <div>
                    {prop.variants.map((variant) => {
                      const line = variant.line ?? meta.variants?.find(({ label }) => label === variant.label)?.line;
                      const evidence = sourceLink({
                        kind: 'git',
                        repo: snapshot.repository,
                        rev: snapshot.revision,
                        path: meta.source_path,
                        lines: line === undefined ? undefined : `L${line}`,
                      });
                      return (
                        <div key={variant.label} className="hub-prop-variant">
                          <code className="hub-code">{variant.label}</code>{' '}
                          <a
                            className="hub-link"
                            href={evidence.href}
                            title={evidence.title}
                            rel="noreferrer"
                            aria-label={`${prop.prop} · ${variant.label} · ${variantStatus[variant.status]} 근거`}
                          >
                            {variantStatus[variant.status]}
                          </a>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <span className={prop.optional ? 'hub-badge-optional' : 'hub-badge-required'}>
                    {prop.optional ? '선택' : '필수'}
                  </span>
                )}
              </td>
              <td {...cell(2)}>
                {label(2)}
                <code className="hub-code">{prop.type}</code>
              </td>
              <td {...cell(3)}>
                {label(3)}
                {prop.default !== undefined ? <code className="hub-code">{prop.default}</code> : <span className="hub-muted">—</span>}
              </td>
              <td {...cell(4)}>
                {label(4)}
                {prop.jsdoc ? <span>{prop.jsdoc}</span> : <span className="hub-muted">—</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <dl className="hub-snapshot-meta">
        <div>
          <dt>상속·교차 타입 참조</dt>
          <dd>
            {meta.inherited.length > 0 ? (
              <span className="hub-inline-codes">
                {meta.inherited.map((ref) => (
                  <code key={ref} className="hub-code">{ref}</code>
                ))}
              </span>
            ) : (
              <span className="hub-muted">없음 (이 파일의 선언만 포함)</span>
            )}
          </dd>
        </div>
        <div>
          <dt>컴포넌트 출처</dt>
          <dd>
            <SourceRef
              kind="git"
              repo={snapshot.repository}
              rev={snapshot.revision}
              path={meta.source_path}
              lines={`L${meta.export_line}`}
              status="verified"
            />
          </dd>
        </div>
        <div>
          <dt>스냅샷 기준 커밋</dt>
          <dd>
            <code className="hub-code" title={snapshot.revision}>{snapshot.revision.slice(0, 7)}</code>
            <span className="hub-muted"> ({snapshot.revision})</span>
          </dd>
        </div>
      </dl>
    </section>
  );
}
