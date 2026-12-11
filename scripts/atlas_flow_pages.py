#!/usr/bin/env python3
"""Generate the atlas flow pages (apps/docs/public/atlas/<feature>-flow.html) from each flow.mdx.

Every Mermaid message keeps its sender, receiver, label and direction; rect/alt/else/opt
frames and notes keep their nesting. Step text, evidence status and source refs come from
the page's per-step <details>. The diagram's pinned revision is the one its flow.mdx link
line names, so a re-pin of the page's frontmatter alone does not change the diagram.

  python scripts/atlas_flow_pages.py            # rewrite every page
  python scripts/atlas_flow_pages.py --check    # fail if a page differs from its source
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, 'apps/docs')
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'atlas_flow')


def read(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as f:
        return f.read()

FEATURES = {
    'voc': dict(name='VOC', mark=('#5e6ad2', '#ffffff', '--entity-icon-voc'), what='분류 대기열·상세 조회와 분류 확정',
                phases=[('read', '조회', 1, 4), ('write', '분류 확정', 5, 12)]),
    'task': dict(name='Task', mark=('#27a644', '#ffffff', '--entity-icon-task'), what='목록·상세 조회와 상태 변경',
                 phases=[('read', '조회', 1, 2), ('write', '상태 변경', 3, 8)]),
    'survey': dict(name='설문', mark=('#8b5cf6', '#ffffff', '--entity-icon-survey'), what='관리 목록, 응답 폼과 제출',
                   phases=[('read', '목록 조회', 1, 2), ('form', '응답 폼', 3, 4), ('write', '제출', 5, 9)],
                   # This note opens step 3 (the link that leads to the form), not the end of step 2.
                   note_steps={'별도로 전달된 설문 링크': 3}),
    'permission-requests': dict(name='권한 요청', mark=None, what='보내기, 검토 상세와 결정',
                                phases=[('send', '보내기', 1, 2), ('read', '검토 상세', 3, 4), ('write', '결정', 5, 9)]),
}
PHASE_CLASS = ['p-1', 'p-2', 'p-3']
# Same words as the portal's EvidenceStatus badge (apps/docs/components/atlas/evidence-status.tsx).
STATUS_KO = {'verified': '검증됨', 'inferred': '추론', 'unknown': '미확인', 'blocked': '차단됨'}
NO_STATUS = '원본에 단계 표시 없음'
LINK = re.compile(r'\]\(/atlas/(?P<page>[\w-]+-flow\.html)\)[^\n]*?`(?P<repo>[\w.-]+/[\w.-]+)@(?P<rev>[0-9a-f]{40})`')
NUM = re.compile(r'^(\d+)\.\s*(.*)$')


def frontmatter(src):
    m = re.match(r'^---\n(.*?)\n---\n', src, re.S)
    data = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(':')
        data[k.strip()] = v.strip()
    return data, src[m.end():]


def parse_mermaid(blocks, note_steps):
    participants, order = {}, []
    root = []
    stack = [{'kind': 'root', 'operands': [['', root]]}]
    step = 0

    def cur():
        return stack[-1]['operands'][-1][1]

    for block in blocks:
        for raw in block.splitlines():
            line = raw.strip()
            if not line or line == 'sequenceDiagram' or line.startswith('accTitle'):
                continue
            m = re.match(r'^participant (\w+) as (.+)$', line)
            if m:
                if m.group(1) not in participants:
                    participants[m.group(1)] = m.group(2).strip()
                    order.append(m.group(1))
                continue
            m = re.match(r'^(rect|alt|opt|else)\b\s*(.*)$', line)
            if m:
                kind, label = m.group(1), m.group(2).strip()
                n = NUM.match(label)
                if n:
                    label = n.group(2)
                if kind == 'rect':
                    label = ''
                if kind == 'else':
                    stack[-1]['operands'].append([label, []])
                else:
                    frame = {'kind': 'transaction' if kind == 'rect' else kind, 'operands': [[label, []]]}
                    cur().append(frame)
                    stack.append(frame)
                continue
            if line == 'end':
                stack.pop()
                continue
            m = re.match(r'^Note over ([\w, ]+):\s*(.*)$', line)
            if m:
                over = [p.strip() for p in m.group(1).split(',')]
                text = m.group(2).strip()
                top = stack[-1]
                if top['kind'] == 'transaction' and not top['operands'][0][0] and not top['operands'][0][1]:
                    top['operands'][0][0] = text
                    continue
                n = NUM.match(text)
                item = {'note': True, 'over': over, 'label': text, 'step': step}
                if n:
                    item['step'] = step = int(n.group(1))
                    item['label'] = n.group(2)
                else:
                    # An unnumbered note belongs to the step before it, unless the feature says otherwise.
                    item['step'] = next((s for k, s in note_steps.items() if text.startswith(k)), step)
                    if item['step'] == 0:
                        raise SystemExit('note before any step number: ' + line)
                cur().append(item)
                continue
            m = re.match(r'^(\w+)\s*(-->>|->>)\s*(\w+)\s*:\s*(.*)$', line)
            if m:
                frm, arrow, to, label = m.groups()
                n = NUM.match(label)
                if n:
                    step, label = int(n.group(1)), n.group(2)
                if step == 0:
                    raise SystemExit('message before any step number: ' + line)
                cur().append({'from': frm, 'to': to, 'label': label, 'response': arrow == '-->>', 'step': step})
                continue
            raise SystemExit('unparsed mermaid line: ' + line)
    assert len(stack) == 1, 'unbalanced frames'
    return [{'id': k, 'label': participants[k]} for k in order], root


def strip_mdx(text):
    text = re.sub(r'<SourceRef[^>]*/>', '', text)
    text = re.sub(r'<EvidenceStatus[^>]*/>', '', text)
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if re.match(r'^\|\s*-', line):
            continue
        if line.startswith('|'):
            cells = [c.strip() for c in line.strip('|').split('|')]
            if cells[0] in ('결정',):
                continue
            line = cells[0] + ' → ' + cells[1] + ': ' + ' '.join(cells[2:])
        if line:
            lines.append(line)
    out = ' '.join(lines)
    out = out.replace('`', '')
    return re.sub(r'\s+', ' ', out).strip()


def parse_details(body):
    details = []
    for m in re.finditer(r'<details>\s*<summary>(.*?)</summary>(.*?)</details>', body, re.S):
        summary, inner = m.group(1).strip(), m.group(2)
        sm = re.match(r'^\*\*(\d+)(?:[–-](\d+))?단계\.\*\*\s*(.*)$', summary)
        statuses = re.findall(r'<EvidenceStatus status="(\w+)"', inner)
        refs = []
        for r in re.finditer(r'<SourceRef\s([^>]*)/>', inner):
            attrs = dict(re.findall(r'(\w+)="([^"]*)"', r.group(1)))
            ref = '/'.join(attrs['path'].split('/')[-2:]) + ' ' + attrs['lines']
            if attrs.get('status'):
                ref += f" ({STATUS_KO.get(attrs['status'], attrs['status'])})"
            refs.append(ref)
        entry = {'title': (sm.group(3) if sm else summary), 'desc': strip_mdx(inner), 'statuses': statuses, 'refs': refs}
        if sm:
            entry['steps'] = list(range(int(sm.group(1)), int(sm.group(2) or sm.group(1)) + 1))
        details.append(entry)
    return details


def walk(items):
    for item in items:
        if 'operands' in item:
            for _, children in item['operands']:
                yield from walk(children)
        else:
            yield item


def build(feature):
    cfg = FEATURES[feature]
    rel = f'content/docs/features/{feature}/flow.mdx'
    with open(os.path.join(DOCS, rel), encoding='utf-8') as f:
        src = f.read()
    fm, body = frontmatter(src)
    link = next((m for m in LINK.finditer(body) if m.group('page') == f'{feature}-flow.html'), None)
    if not link:
        raise SystemExit(f'{rel}: no link line to /atlas/{feature}-flow.html naming the pinned revision')
    rev = link.group('rev')
    blocks = re.findall(r'```mermaid\n(.*?)```', body, re.S)
    participants, sequence = parse_mermaid(blocks, cfg.get('note_steps', {}))
    labels = {p['id']: p['label'] for p in participants}
    details = parse_details(body)
    numbered = [d for d in details if 'steps' in d]
    extra = [d for d in details if 'steps' not in d]
    items = list(walk(sequence))
    step_numbers = sorted({i['step'] for i in items})
    assert step_numbers == list(range(1, max(step_numbers) + 1)), step_numbers
    covered = sorted(n for d in numbered for n in d['steps'])
    assert covered == step_numbers, (covered, step_numbers)

    steps = []
    for n in step_numbers:
        d = next(d for d in numbered if n in d['steps'])
        msgs = [i for i in items if i['step'] == n]
        first = next((i for i in msgs if not i.get('note')), msgs[0])
        if first.get('note'):
            frm, to = ' · '.join(labels[p] for p in first['over']), '—'
        else:
            frm = labels[first['from']]
            tos = []
            for i in msgs:
                if i.get('note'):
                    continue
                t = labels[i['to']]
                if t not in tos and t != frm:
                    tos.append(t)
            to = ' → '.join(tos[:3]) or frm
        lines = [('※ ' if i.get('note') else '') + i['label'] for i in msgs]
        if len(lines) > 10:
            lines = lines[:9] + [f'… 외 {len(lines) - 9}개 메시지']
        phase = next(p for p in cfg['phases'] if p[2] <= n <= p[3])
        rng = d['steps']
        title = d['title'] + (f' ({rng.index(n) + 1}/{len(rng)})' if len(rng) > 1 else '')
        statuses = sorted(set(d['statuses']))
        steps.append({
            'n': n,
            'phase': phase[0],
            'title': title,
            'short': first['label'],
            'desc': d['desc'] + (f' (이 설명은 {rng[0]}–{rng[-1]}단계를 함께 다룹니다.)' if len(rng) > 1 else ''),
            'code': '\n'.join(lines),
            'fromLabel': frm,
            'toLabel': to,
            'evidence': ' · '.join(STATUS_KO.get(s, s) for s in statuses) or NO_STATUS,
            'refs': ' · '.join(d['refs']) or '원본 문서에 근거 링크 없음',
        })
    for p in participants:
        touched = sorted({i['step'] for i in items if not i.get('note') and p['id'] in (i['from'], i['to'])}
                         | {i['step'] for i in items if i.get('note') and p['id'] in i['over']})
        count = sum(1 for i in items if not i.get('note') and p['id'] in (i['from'], i['to']))
        p['desc'] = f"원본 흐름의 참여자 ‘{p['label']}’입니다. 메시지 {count}개에 등장하고, 관여하는 단계는 {', '.join(map(str, touched))}입니다."
    data = {
        'source': 'apps/docs/' + rel,
        'repository': link.group('repo'),
        'revision': rev,
        'phases': [{'key': p[0], 'label': p[1], 'cls': PHASE_CLASS[i], 'index': i + 1} for i, p in enumerate(cfg['phases'])],
        'participants': participants,
        'steps': steps,
        'sequence': sequence,
    }
    return fm, data, extra


def page(feature):
    cfg = FEATURES[feature]
    fm, data, extra = build(feature)
    name, rev = cfg['name'], data['revision']
    plist = ', '.join(p['label'] for p in data['participants'])
    nsteps = len(data['steps'])
    n_part = len(data['participants'])
    width = 920 if n_part <= 4 else 1000
    if cfg['mark']:
        bg, fg, token = cfg['mark']
        mark_css = f'  h1 .entity-mark{{display:inline-block;background:{bg};color:{fg};border-radius:var(--radius-md);padding:0 8px}}\n'
        token_note = f'   entity mark {token} {bg} / fg {fg},\n'
    else:
        mark_css = '  h1 .entity-mark{display:inline-block;background:var(--accent-primary-soft);color:var(--accent-primary);border-radius:var(--radius-md);padding:0 8px}\n'
        token_note = '   no entity token for permission requests: mark uses --accent-primary-soft,\n'
    extra_css = (mark_css +
                 '  .p-1{color:var(--text-info-label)} .p-2{color:var(--accent-primary)} .p-3{color:var(--phase-3)}\n'
                 '  .note-box{fill:var(--surface-card);stroke:var(--border-card);stroke-width:1.2}\n'
                 '  .step .note-label{fill:var(--text-secondary);font-size:12px;font-weight:600}\n'
                 '  .step.active .note-box{stroke:var(--accent-primary);stroke-width:2}\n'
                 '  .step.active .note-label{fill:var(--accent-primary)}\n')
    style = '<style>\n' + read('style.css') + extra_css + '</style>'
    tabs = ['<button class="tab" role="tab" aria-selected="true" data-filter="all">전체 흐름</button>']
    circ = '①②③④'
    for i, p in enumerate(data['phases']):
        tabs.append(f'<button class="tab" role="tab" aria-selected="false" data-filter="{p["key"]}">{circ[i]} {html.escape(p["label"])}</button>')
    status = fm.get('status', 'unknown')
    doc_url = f'/docs/features/{feature}/flow/'
    checks = [
        f'시범 적용본입니다. 원본은 지식허브의 <a href="{doc_url}">{html.escape(name)} 흐름 문서</a>이고, 이 페이지는 그 위에 얹은 시각화입니다.',
        f'원본 문서 상태는 <code>{html.escape(status)}</code>입니다.' + (' 원본이 아직 draft라서 내용이 바뀔 수 있습니다.' if status == 'draft' else ''),
        '화살표, 방향, alt·opt 구간과 노트는 원본 Mermaid를 그대로 옮겼고, 단계 설명과 근거는 원본의 단계별 설명에서 가져왔습니다. 원본에 단계별 근거 표시가 없으면 “' + NO_STATUS + '”으로 보여 줍니다.',
    ]
    if feature == 'survey':
        checks.append('원본에서 번호가 없는 메시지와 노트는 바로 앞 번호의 단계에 묶었습니다. 응답 폼으로 이어지는 설문 링크 노트만 3단계에 묶었습니다.')
    checks.append(f'이 페이지는 <code>scripts/atlas_flow_pages.py</code>가 원본에서 만듭니다. 원본이 바뀌면 이 스크립트로 다시 만들어야 하고, 다시 만들지 않으면 검사가 실패합니다.')
    checks_html = '\n'.join(f'        <li>{c}</li>' for c in checks)
    extra_html = ''
    for e in extra:
        refs = ' · '.join(e['refs']) or '원본 문서에 근거 링크 없음'
        extra_html += (f'    <section class="card panel">\n      <h2>{html.escape(e["title"])}</h2>\n'
                       f'      <p style="margin:0 0 8px;color:var(--text-secondary);font-size:13px">{html.escape(e["desc"])}</p>\n'
                       f'      <div class="refs">근거 · analytics-platform@<code>{rev[:7]}</code> · {html.escape(refs)}</div>\n    </section>\n')
    data_json = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    lead = f"{html.escape(fm['description'])}의 흐름을 {html.escape(plist)} 사이의 메시지로 따라가는 시퀀스 다이어그램이에요. 단계를 누르거나 재생하면 각 메시지를 살펴볼 수 있습니다."
    return f'''<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="color-scheme" content="light dark" />
<title>{html.escape(name)} 흐름 다이어그램 — 시범 적용</title>
<!--
  Pilot diagram for hjung3113/knowledge-hub, {name} flow.
  Source of truth: {data['source']}
  (status: {status})
  source_repository: {data['repository']}
  source_revision: {rev}
  Generated by scripts/atlas_flow_pages.py; do not edit by hand. Every Mermaid message keeps
  its sender, receiver, label and direction, and every rect/alt/opt frame and note keeps
  its nesting. Step text and evidence come from the page's per-step <details>.
  Layout, styles and behaviour follow the Finding pilot (finding-flow.html, #160).
  Design tokens: analytics-platform Pack 17, packages/sdk/ui/src/styles/tokens.css
{token_note}   same palette as the Finding pilot otherwise.
  Platform is light-first; the dark scheme here is a best-effort fallback.
  Standalone offline file: no external fonts, scripts, or images.
-->
{style}
</head>
<body>
<div class="wrap">
  <header class="top">
    <div>
      <div class="label">Knowledge Hub · Atlas — Pilot</div>
      <h1><span class="entity-mark">{html.escape(name)}</span> {html.escape(cfg['what'])} 흐름</h1>
      <p class="lead">{lead}</p>
      <p class="srcnote">원본: <a href="{doc_url}">지식허브 {html.escape(name)} 흐름 문서</a> (status: {html.escape(status)}) · <code>{html.escape(data['repository'])}@{rev}</code></p>
    </div>
    <div class="meta">
      <span class="chip">원본 <b>MDX</b></span>
      <span class="chip">형식 <b>Sequence</b></span>
      <span class="chip">단계 <b>{nsteps}</b></span>
    </div>
  </header>
  <div class="controls" role="region" aria-label="다이어그램 제어">
    <div class="tabs" role="tablist" aria-label="구간">
      {chr(10).join('      ' + t for t in tabs).strip()}
    </div>
    <div class="playbar">
      <button class="btn" id="prevBtn" aria-label="이전 단계">← 이전</button>
      <button class="btn primary" id="playBtn">▶ 재생</button>
      <button class="btn" id="nextBtn" aria-label="다음 단계">다음 →</button>
      <span class="counter" id="counter">1 / {nsteps}</span>
    </div>
  </div>
  <div class="progress" aria-hidden="true"><i id="bar"></i></div>
  <div class="grid">
    <section class="card" aria-label="시퀀스 다이어그램">
      <div class="card-head">
        <h2>Sequence — {html.escape(' → '.join(p['label'] for p in data['participants']))}</h2>
        <div class="legend"><span><i class="l-solid"></i> 요청</span><span><i class="l-dash"></i> 응답</span><span><i class="l-tx"></i> 트랜잭션</span></div>
      </div>
      <div class="diagram-scroll">
      <svg id="diagram" width="{width}" role="img" aria-label="{html.escape(name)} 시퀀스 다이어그램" style="display:block;min-width:720px;width:100%;height:auto">
        <defs><marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M1,1 L9,5 L1,9 z" fill="#667083"/></marker></defs>
        <g id="lifelines"></g><g id="sequence"></g><g id="participants"></g>
      </svg>
      </div>
      <div style="padding:10px 16px 12px;border-top:1px solid var(--border-card);font-size:12px;color:var(--text-muted)">alt 프레임에서는 조건에 해당하는 구간 하나만 실행되고, opt 프레임은 조건이 맞을 때만 실행됩니다. 참여자, 화살표, 노트 또는 단계 목록을 누르면 상세 카드가 바뀝니다. 휴대폰에서는 다이어그램을 옆으로 밀어 볼 수 있습니다.</div>
    </section>
    <aside class="card detail" id="detail" aria-live="polite">
      <div class="phase p-1" id="dPhase"></div>
      <h3 id="dTitle"></h3>
      <p id="dDesc"></p>
      <div class="code" id="dCode"></div>
      <dl class="kv"><dt>보내는 쪽</dt><dd id="dFrom"></dd><dt>받는 쪽</dt><dd id="dTo"></dd><dt>근거 상태</dt><dd id="dEvidence"></dd></dl>
      <div class="refs" id="dRefs"></div>
    </aside>
  </div>
  <section class="steps">
    <h2>단계 목록 — 눌러서 이동</h2>
    <div class="step-list" id="stepList"></div>
  </section>
  <div class="bottom" style="grid-template-columns:1fr">
{extra_html}    <section class="card panel">
      <h2>이 페이지에 대해</h2>
      <ul class="check">
{checks_html}
      </ul>
    </section>
  </div>
  <div class="foot"><span>{html.escape(name)} 흐름 다이어그램 · 시범 적용</span><span>출처: flow.mdx · analytics-platform@{rev[:7]}</span></div>
</div>
<script type="application/json" id="flow-data">{data_json}</script>
<script>
{read('render.js')}
</script>
</body>
</html>
'''


def output_path(feature):
    return os.path.join(DOCS, 'public/atlas', f'{feature}-flow.html')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='fail if a committed page differs from its source')
    parser.add_argument('features', nargs='*', help='features to generate (default: all)')
    args = parser.parse_args(argv)
    unknown = sorted(set(args.features) - set(FEATURES))
    if unknown:
        parser.error('unknown feature: ' + ', '.join(unknown))
    stale = []
    for feature in args.features or list(FEATURES):
        text, out = page(feature), output_path(feature)
        if args.check:
            try:
                with open(out, encoding='utf-8') as f:
                    same = f.read() == text
            except FileNotFoundError:
                same = False
            if not same:
                stale.append(os.path.relpath(out, ROOT))
        else:
            with open(out, 'w', encoding='utf-8') as f:
                f.write(text)
            print('wrote', os.path.relpath(out, ROOT))
    if stale:
        print('out of date (run python scripts/atlas_flow_pages.py): ' + ', '.join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
