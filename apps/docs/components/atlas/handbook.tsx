import type { ReactNode } from 'react';
import type { z } from 'zod';
import { parseMarks, type markKind, type markTone, type tierTone } from '@/lib/handbook-schema.mjs';

type Tone = z.infer<typeof markTone>;
type TierTone = z.infer<typeof tierTone>;
type MarkKind = z.infer<typeof markKind>;

// A raw capture with a separate SVG layer of boxes and numbered pins in the capture's pixel space.
export function Shot({ src, alt, label, width, height, marks, children }: {
  src: string; alt: string; label: string; width: string; height: string; marks?: string; children?: ReactNode;
}) {
  const parsed = marks ? parseMarks(marks) : [];
  return (
    <figure className="hub-shot not-prose">
      <div className="hub-shot-frame">
        <img src={src} alt={alt} width={width} height={height} loading="lazy" />
        {parsed.length > 0 && (
          <svg className="hub-shot-marks" viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
            {parsed.map((mark, index) => mark.kind === 'box'
              ? <rect key={index} data-tone={mark.tone as Tone} x={mark.x} y={mark.y} width={mark.w} height={mark.h} />
              : (
                <g key={index} className="hub-shot-pin">
                  <circle cx={mark.cx} cy={mark.cy} r="17" />
                  <text x={mark.cx} y={mark.cy + 6}>{mark.label}</text>
                </g>
              ))}
          </svg>
        )}
      </div>
      <figcaption><b>{label}</b> {children}</figcaption>
    </figure>
  );
}

export function Tier({ title, tone, note, children }: { title: string; tone: TierTone; note?: string; children?: ReactNode }) {
  return (
    <section className="hub-tier not-prose" data-tone={tone} aria-label={title}>
      <header><b>{title}</b>{note && <span>{note}</span>}</header>
      <div className="hub-tier-body">{children}</div>
    </section>
  );
}

export function TierGroup({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="hub-tier-group">
      <b>{title}</b>
      {children}
    </div>
  );
}

const markLabels = {
  plat: '플랫폼이 그림',
  menu: '메뉴가 그림',
  slot: '자리는 플랫폼, 내용은 메뉴',
  new: '다른 플랫폼 문서에서 찾지 못한 기능',
  inhouse: '사내에서 할 일',
  undecided: '정하지 않음',
} satisfies Record<MarkKind, string>;

// A legend swatch; the visible text that names it follows in the prose.
export function Mark({ kind }: { kind: MarkKind }) {
  return <span className="hub-mark" data-kind={kind} role="img" aria-label={markLabels[kind]} />;
}
