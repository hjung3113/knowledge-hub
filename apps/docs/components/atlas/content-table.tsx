import { Children, cloneElement, isValidElement, useId } from 'react';
import type { ReactElement, ReactNode, TableHTMLAttributes } from 'react';
import defaultMdxComponents from 'fumadocs-ui/mdx';
import { SourceRef } from './source-ref';

type TablePart = ReactElement<{ children?: ReactNode; role?: string }>;

function parts(children: ReactNode): TablePart[] {
  return Children.toArray(children).filter(isValidElement) as TablePart[];
}

function containsSourceRef(node: TablePart): boolean {
  return node.type === SourceRef || parts(node.props.children).some(containsSourceRef);
}

export function ContentTable({ children, className, ...props }: TableHTMLAttributes<HTMLTableElement>) {
  const id = useId();
  const sections = parts(children);
  const head = sections.find((section) => section.type === 'thead');
  const body = sections.find((section) => section.type === 'tbody');
  const headerRows = parts(head?.props.children);
  const headers = parts(headerRows[0]?.props.children);
  const rows = parts(body?.props.children);

  // GFM tables have one header row and one cell per column. Preserve the
  // default renderer for unrelated tables and other table structures.
  if (sections.length !== 2 || !body || headerRows.length !== 1 || !headers.length
    || !rows.some(containsSourceRef)) {
    return <defaultMdxComponents.table {...props} className={className}>{children}</defaultMdxComponents.table>;
  }

  return (
    <defaultMdxComponents.table
      {...props}
      role="table"
      className={className ? `hub-source-table ${className}` : 'hub-source-table'}
    >
      <thead role="rowgroup">
        <tr role="row">
          {headers.map((header, index) => (
            <th key={index} {...header.props} id={`${id}-${index}`} role="columnheader" scope="col">{header.props.children}</th>
          ))}
        </tr>
      </thead>
      <tbody role="rowgroup">
        {rows.map((row) => cloneElement(row, { role: 'row' },
          parts(row.props.children).map((cell, index) => (
            <td key={index} {...cell.props} role="cell" headers={`${id}-${index}`}>
              <span className="hub-source-table-label" aria-hidden="true">{headers[index]?.props.children}</span>
              {cell.props.children}
            </td>
          )),
        ))}
      </tbody>
    </defaultMdxComponents.table>
  );
}
