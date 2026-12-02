import { z } from 'zod';

// Handbook figures: a raw capture under public/learn/ plus a separate annotation layer,
// so a retaken capture keeps its marks (docs/handbook.md §7).
export const markTone = z.enum(['plat', 'menu', 'slot', 'hl']);
export const markKind = z.enum(['plat', 'menu', 'slot', 'new', 'inhouse', 'undecided']);
export const tierTone = z.enum(['menu', 'plat', 'fw', 'ops', 'infra']);

const number = /^(?:0|[1-9]\d{0,4})$/;

// "box <tone> x y w h; pin <label> cx cy" in the capture's pixel space.
export function parseMarks(source) {
  const marks = [];
  for (const raw of source.split(';')) {
    const entry = raw.trim();
    if (!entry) continue;
    const [kind, name, ...rest] = entry.split(/\s+/);
    if (!rest.every((value) => number.test(value))) throw new Error(`expected whole pixel numbers: ${entry}`);
    const values = rest.map(Number);
    if (kind === 'box') {
      if (!markTone.safeParse(name).success || values.length !== 4) throw new Error(`expected box <tone> x y w h: ${entry}`);
      const [x, y, w, h] = values;
      if (!w || !h) throw new Error(`box needs a size: ${entry}`);
      marks.push({ kind, tone: name, x, y, w, h });
    } else if (kind === 'pin') {
      if (!/^[1-9]\d?$/.test(name ?? '') || values.length !== 2) throw new Error(`expected pin <1-99> cx cy: ${entry}`);
      marks.push({ kind, label: name, cx: values[0], cy: values[1] });
    } else {
      throw new Error(`unknown mark: ${entry}`);
    }
  }
  return marks;
}

const pixels = z.string().regex(number, 'Expected whole pixels');

export const shotSchema = z.strictObject({
  src: z.string().regex(/^\/learn\/[a-z\d/-]+\.(?:jpg|png)$/, 'Expected an image under /learn/'),
  alt: z.string().trim().min(1),
  label: z.string().trim().min(1),
  width: pixels,
  height: pixels,
  marks: z.string().optional(),
}).superRefine((shot, ctx) => {
  if (shot.marks === undefined) return;
  let marks;
  try {
    marks = parseMarks(shot.marks);
  } catch (error) {
    ctx.addIssue({ code: 'custom', path: ['marks'], message: error.message });
    return;
  }
  const width = Number(shot.width);
  const height = Number(shot.height);
  for (const mark of marks) {
    const [right, bottom] = mark.kind === 'box' ? [mark.x + mark.w, mark.y + mark.h] : [mark.cx, mark.cy];
    if (right > width || bottom > height) {
      ctx.addIssue({ code: 'custom', path: ['marks'], message: `mark falls outside the ${width}x${height} capture` });
    }
  }
});

export const handbookAttributes = new Map([
  ['Shot', shotSchema],
  ['Tier', z.strictObject({ title: z.string().trim().min(1), tone: tierTone, note: z.string().trim().min(1).optional() })],
  ['TierGroup', z.strictObject({ title: z.string().trim().min(1) })],
  ['Mark', z.strictObject({ kind: markKind })],
]);
