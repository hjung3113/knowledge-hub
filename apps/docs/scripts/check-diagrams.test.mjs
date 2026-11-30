import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { checkLikeC4, checkMermaid } from './check-diagrams.mjs';

const vocFrontendOperations = {
  voc_frontend: ['voc_inbox_route', 'list'],
  voc_frontend_triage_list: ['voc_triage_route', 'list'],
  voc_frontend_detail: ['voc_feature_inbox', 'detail'],
  voc_frontend_triage_detail: ['voc_triage_list_screen', 'detail'],
  voc_frontend_update: ['voc_triage_list_screen', 'patch'],
};
const vocBackendIds = [
  'voc_api_service', 'voc_service_read', 'voc_service_write',
  'voc_read_tables', 'voc_conversation_tables', 'voc_detail_support',
  'voc_write_tables', 'voc_authorization', 'voc_owner_validation', 'voc_analytics_area_validation',
  'voc_supporting_tables',
];
const taskFrontendOperations = {
  task_frontend_list: [['task_list_route'], 'list'],
  task_frontend_board: [['task_board_route'], 'list'],
  task_frontend_detail: [['task_list_screen', 'task_board_screen', 'task_detail_parts'], 'detail'],
  task_frontend_update: [['task_board_screen', 'task_detail_parts'], 'patch'],
};
const taskBackendIds = [
  'task_api_service', 'task_service_read', 'task_service_write', 'task_read_tables',
  'task_list_filter_tables', 'task_detail_support', 'task_write_tables', 'task_authorization',
  'task_source_authorization', 'task_source_endpoint_authorization', 'task_replay_authorization', 'task_supporting_tables',
  'task_release_tables', 'task_recovery',
];
const surveyFrontendOperations = {
  survey_frontend_list: ['survey_list_route', 'list'],
  survey_frontend_form: ['survey_respond_route', 'form'],
  survey_frontend_submit: ['survey_respond_route', 'submit'],
};
const surveyBackendIds = [
  'survey_api_service', 'survey_service_read', 'survey_service_write',
  'survey_read_tables', 'survey_write_tables', 'survey_authorization_admin', 'survey_authorization',
  'survey_authorization_admin_rows',
  'survey_follow_up_filter', 'survey_follow_up_resolution', 'survey_supporting_tables',
];
const permreqFrontendOperations = {
  permreq_frontend_create: ['permreq_create_route', 'create'],
  permreq_frontend_detail: ['permreq_review_route', 'detail'],
  permreq_frontend_decision: ['permreq_selected_detail', 'decision'],
};
const permreqBackendIds = [
  'permreq_review_drawer', 'permreq_api_service', 'permreq_create_write', 'permreq_create_tables',
  'permreq_detail_read', 'permreq_detail_tables', 'permreq_source_metadata', 'permreq_source_voc',
  'permreq_decision_handlers', 'permreq_decision_write', 'permreq_decision_approve', 'permreq_decision_deny',
  'permreq_decision_review', 'permreq_authorization', 'permreq_authorization_rows',
  'permreq_request_eligibility', 'permreq_self_approval', 'permreq_supporting_tables',
];

function hasDirectedPath({ edges }, entry, operation) {
  const reachable = new Set([entry]);
  for (const node of reachable) {
    if (node === operation) return true;
    for (const { source, target } of edges) {
      if (source === node) reachable.add(target);
    }
  }
  return false;
}

test('Mermaid reports the fence location and skips code examples in other languages', async (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'mermaid-gate-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  writeFileSync(path.join(root, 'example.mdx'), [
    '---', 'title: Test', '---', '', '````md', '```mermaid', 'wrong', '```', '````', '',
    '```mermaid', 'sequenceDiagram', '  A->>B: Test', '```', '',
    '```mermaid', 'sequenceDiagram', '  wrong', '```',
  ].join('\n'));
  const issues = await checkMermaid(root);
  assert.equal(issues.length, 1);
  assert.match(issues[0], /^example\.mdx:16:1:/);
});

test('LikeC4 reports an invalid model and its source file', (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'likec4-gate-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  mkdirSync(path.join(root, 'broken'));
  writeFileSync(path.join(root, 'broken', 'broken.c4'), 'specification { element }');
  const issues = checkLikeC4(root);
  assert.equal(issues.length, 1);
  assert.match(issues[0], /broken\.c4/);
});

test('Finding split keeps the component view coverage and the API handoff', (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'finding-views-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const model = fileURLToPath(new URL('../../../atlas/models/platform', import.meta.url));
  const cli = fileURLToPath(new URL('../node_modules/.bin/likec4', import.meta.url));
  const outfile = path.join(root, 'platform.json');
  const result = spawnSync(cli, ['export', 'json', '--skip-layout', model, '-o', outfile], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.error?.message ?? result.stderr);
  const { views } = JSON.parse(readFileSync(outfile, 'utf8'));
  const frontendIds = ['finding_frontend', 'finding_frontend_detail', 'finding_frontend_update'];
  const stepIds = [
    'finding_api_service', 'finding_service_read', 'finding_service_write',
    'finding_read_tables', 'finding_write_tables', 'finding_authorization',
    'finding_owner_validation', 'finding_supporting_tables',
  ];
  assert.deepEqual(Object.keys(views).sort(),
    [
      ...frontendIds, ...stepIds, ...Object.keys(vocFrontendOperations), ...vocBackendIds,
      ...Object.keys(taskFrontendOperations), ...taskBackendIds,
      ...Object.keys(surveyFrontendOperations), ...surveyBackendIds,
      ...Object.keys(permreqFrontendOperations), ...permreqBackendIds,
      'index', 'platform_containers', 'platform_context',
    ].sort());

  const frontend = frontendIds.map((id) => views[id]);
  const steps = stepIds.map((id) => views[id]);
  const backend = views.finding_api_service;
  const nodeIds = (view) => view.nodes.map(({ id }) => id);
  const relationIds = (view) => view.edges.flatMap(({ relations }) => relations);
  assert.equal(new Set(frontend.flatMap(nodeIds)).size, 17);
  assert.equal(new Set(frontend.flatMap(relationIds)).size, 14);
  assert.equal(new Set(steps.flatMap(nodeIds)).size, 41);
  assert.equal(new Set(steps.flatMap(relationIds)).size, 49);
  assert.equal(new Set([...frontend, ...steps].flatMap(nodeIds)).size, 54);
  assert.equal(new Set([...frontend, ...steps].flatMap(relationIds)).size, 63);
  const handoffs = [
    ['finding_screen_route', 'list_operation'],
    ['feature_findings', 'detail_operation'],
    ['full_finding_detail', 'patch_operation'],
  ];
  for (const [index, [entry, operation]] of handoffs.entries()) {
    const id = `platform.platform_api.${operation}`;
    const entryId = `platform.platform_web.finding.${entry}`;
    assert.ok(hasDirectedPath(frontend[index], entryId, id), `${entryId} → ${id}`);
    assert.ok(backend.edges.some(({ source, target }) => source.endsWith('_handler') && target === id), id);
  }
});

test('VOC component views connect each frontend path and handler to its API operation', (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'voc-views-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const model = fileURLToPath(new URL('../../../atlas/models/platform', import.meta.url));
  const cli = fileURLToPath(new URL('../node_modules/.bin/likec4', import.meta.url));
  const outfile = path.join(root, 'platform.json');
  const result = spawnSync(cli, ['export', 'json', '--skip-layout', model, '-o', outfile], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.error?.message ?? result.stderr);
  const { views } = JSON.parse(readFileSync(outfile, 'utf8'));
  for (const id of [...Object.keys(vocFrontendOperations), ...vocBackendIds]) {
    assert.ok(views[id], id);
  }
  for (const [id, [entry, operation]] of Object.entries(vocFrontendOperations)) {
    const entryId = `platform.platform_web.voc.${entry}`;
    const targetId = `platform.platform_api.voc_${operation}_operation`;
    assert.ok(hasDirectedPath(views[id], entryId, targetId), `${id}: ${entryId} → ${targetId}`);
  }
  for (const operation of ['list', 'detail', 'patch']) {
    const handler = `platform.platform_api.voc_${operation}_handler`;
    const operationId = `platform.platform_api.voc_${operation}_operation`;
    assert.ok(views.voc_api_service.edges.some(({ source, target }) =>
      source === handler && target === operationId), operationId);
  }
});

test('Task component views connect each frontend path and handler to its API operation', (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'task-views-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const model = fileURLToPath(new URL('../../../atlas/models/platform', import.meta.url));
  const cli = fileURLToPath(new URL('../node_modules/.bin/likec4', import.meta.url));
  const outfile = path.join(root, 'platform.json');
  const result = spawnSync(cli, ['export', 'json', '--skip-layout', model, '-o', outfile], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.error?.message ?? result.stderr);
  const { views } = JSON.parse(readFileSync(outfile, 'utf8'));
  for (const id of [...Object.keys(taskFrontendOperations), ...taskBackendIds]) {
    assert.ok(views[id], id);
  }
  for (const [id, [entries, operation]] of Object.entries(taskFrontendOperations)) {
    const targetId = `platform.platform_api.task_${operation}_operation`;
    for (const entry of entries) {
      const entryId = `platform.platform_web.task.${entry}`;
      assert.ok(hasDirectedPath(views[id], entryId, targetId), `${id}: ${entryId} → ${targetId}`);
    }
  }
  const board = views.task_frontend_board;
  const boardScreen = 'platform.platform_web.task.task_board_screen';
  const listOperation = 'platform.platform_api.task_list_operation';
  for (const hook of ['task_board_data', 'task_board_summary']) {
    const hookId = `platform.platform_web.task.${hook}`;
    assert.ok(board.edges.some(({ source, target }) => source === boardScreen && target === hookId), hookId);
    assert.ok(hasDirectedPath(board, hookId, listOperation), `${hookId} → ${listOperation}`);
  }
  const freshEndpoint = views.task_source_endpoint_authorization;
  const replay = views.task_replay_authorization;
  const api = 'platform.platform_api';
  const freshPath = [
    'task_voc_reference', 'task_voc_endpoint_check', 'task_voc_endpoint_provider',
    'task_voc_source_check', 'permission_check', 'task_capability_loader',
  ];
  for (const [index, source] of freshPath.slice(0, -1).entries()) {
    const target = freshPath[index + 1];
    assert.ok(freshEndpoint.edges.some((edge) => edge.source === `${api}.${source}` &&
      edge.target === `${api}.${target}`), `${source} → ${target}`);
  }
  assert.ok(hasDirectedPath(replay, `${api}.task_patch_service`, `${api}.task_voc_source_check`));
  for (const operation of ['list', 'detail', 'patch']) {
    const handler = `platform.platform_api.task_${operation}_handler`;
    const operationId = `platform.platform_api.task_${operation}_operation`;
    assert.ok(views.task_api_service.edges.some(({ source, target }) =>
      source === handler && target === operationId), operationId);
  }
});

test('Survey component views connect each frontend path and handler to its API operation', (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'survey-views-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const model = fileURLToPath(new URL('../../../atlas/models/platform', import.meta.url));
  const cli = fileURLToPath(new URL('../node_modules/.bin/likec4', import.meta.url));
  const outfile = path.join(root, 'platform.json');
  const result = spawnSync(cli, ['export', 'json', '--skip-layout', model, '-o', outfile], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.error?.message ?? result.stderr);
  const { views } = JSON.parse(readFileSync(outfile, 'utf8'));
  for (const id of [...Object.keys(surveyFrontendOperations), ...surveyBackendIds]) {
    assert.ok(views[id], id);
  }
  for (const [id, [entry, operation]] of Object.entries(surveyFrontendOperations)) {
    const entryId = `platform.platform_web.survey.${entry}`;
    const handler = `platform.platform_api.survey_${operation}_handler`;
    const targetId = `platform.platform_api.survey_${operation}_operation`;
    assert.ok(hasDirectedPath(views[id], entryId, targetId), `${id}: ${entryId} → ${targetId}`);
    assert.ok(views.survey_api_service.edges.some(({ source, target }) =>
      source === handler && target === targetId), `${handler} → ${targetId}`);
  }
});

test('Survey Admin authorization shows the explicit-deny decision and both shared permission reads', (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'survey-admin-views-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const model = fileURLToPath(new URL('../../../atlas/models/platform', import.meta.url));
  const cli = fileURLToPath(new URL('../node_modules/.bin/likec4', import.meta.url));
  const outfile = path.join(root, 'platform.json');
  const result = spawnSync(cli, ['export', 'json', '--skip-layout', model, '-o', outfile], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.error?.message ?? result.stderr);
  const { views } = JSON.parse(readFileSync(outfile, 'utf8'));
  const api = 'platform.platform_api';
  const admin = views.survey_authorization_admin;
  assert.ok(hasDirectedPath(admin, `${api}.survey_readable_systems`, `${api}.survey_read_decision`));
  assert.ok(hasDirectedPath(admin, `${api}.survey_readable_systems`, `${api}.survey_check_across`));

  const rows = views.survey_authorization_admin_rows;
  assert.ok(rows);
  const loader = `${api}.task_capability_loader`;
  assert.ok(hasDirectedPath(rows, `${api}.survey_check_across`, loader));
  for (const table of ['permission_grants', 'permission_denies']) {
    const target = `platform.postgresql.${table}`;
    assert.ok(rows.edges.some(({ source, target: end }) => source === loader && end === target), target);
  }
  assert.ok(rows.edges.every(({ source }) => source !== `${api}.permission_check`));
});

test('Permission request API paths and conditional scope checks', async (t) => {
  const root = mkdtempSync(path.join(os.tmpdir(), 'permreq-views-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const model = fileURLToPath(new URL('../../../atlas/models/platform', import.meta.url));
  const cli = fileURLToPath(new URL('../node_modules/.bin/likec4', import.meta.url));
  const outfile = path.join(root, 'platform.json');
  const result = spawnSync(cli, ['export', 'json', '--skip-layout', model, '-o', outfile], { encoding: 'utf8' });
  assert.equal(result.status, 0, result.error?.message ?? result.stderr);
  const { views } = JSON.parse(readFileSync(outfile, 'utf8'));
  for (const [id, [entry, operation]] of Object.entries(permreqFrontendOperations)) {
    assert.ok(views[id], id);
    const entryId = `platform.platform_web.permreq.${entry}`;
    const handlerId = `platform.platform_api.permreq_${operation}_handler`;
    const operationId = `platform.platform_api.permreq_${operation}_operation`;
    assert.ok(hasDirectedPath(views[id], entryId, operationId), `${entryId} → ${operationId}`);
    assert.ok(views.permreq_api_service.edges.some(({ source, target }) =>
      source === handlerId && target === operationId), `${handlerId} → ${operationId}`);
  }
  const web = 'platform.platform_web.permreq';
  assert.ok(
    hasDirectedPath(views.permreq_frontend_detail,
      `${web}.permreq_review_route`, `${web}.permreq_selected_detail`),
    'the review menu reaches the selected-detail entry of the decision view',
  );

  const api = 'platform.platform_api';
  await t.test('the detail scope can return before loading permission rows', () => {
    const { edges } = views.permreq_authorization_rows;
    const resolver = `${api}.task_voc_scope`;
    const loader = `${api}.task_capability_loader`;
    const bypass = `${api}.permreq_detail_scope_admin_return`;
    assert.ok(edges.some(({ source, target, label }) =>
      source === resolver && target === bypass && label.includes('always')));
    assert.ok(edges.some(({ source, target, label }) =>
      source === resolver && target === loader && label.includes('조기 반환하지 않을 때')));
    assert.ok(!hasDirectedPath({ edges }, bypass, loader));
  });

  await t.test('approval has separate Site and Managed System scope checks', () => {
    const { edges } = views.permreq_decision_approve;
    const guards = edges.filter(({ source }) => source === `${api}.permreq_decision_service`);
    assert.ok(guards.some(({ target, label }) =>
      target === `${api}.permreq_scope_narrowing` && label.includes('Site·공정')));
    assert.ok(guards.some(({ target, label }) =>
      target === `${api}.permreq_approval_managed_system_check` && label.includes('granted_managed_system_id')));
  });
});
