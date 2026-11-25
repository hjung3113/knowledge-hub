import type { CSSProperties } from 'react';

export function TokenChip({ token, label, shape }: { token: string; label: string; shape: string }) {
  const style = {
    '--hub-chip-bg': `var(--hub-${token}-bg)`,
    '--hub-chip-fg': `var(--hub-${token}-fg)`,
  } as CSSProperties;

  return (
    <span className="hub-chip not-prose" data-token={token} style={style}>
      <span aria-hidden="true" className="hub-chip-shape" data-shape={shape} />
      {label}
    </span>
  );
}
