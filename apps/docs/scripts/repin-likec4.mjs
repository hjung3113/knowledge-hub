import { dirname } from 'node:path';
import { LikeC4 } from 'likec4';

const path = process.argv[2];
// Read stdin as a stream: readFileSync(0) fails with EAGAIN on a non-blocking pipe
// once the map spans more than one chunk.
process.stdin.setEncoding('utf8');
let input = '';
for await (const chunk of process.stdin) input += chunk;
const request = JSON.parse(input);
const replacements = new Map(Object.entries(request.replacements));
const demote = new Set(request.demote);
const workspace = await LikeC4.fromWorkspace(dirname(path), { logger: false, throwIfInvalid: true });

// LikeC4's computed export supplies the evidence set. Its parser supplies the
// declaration's owner and token offsets, so identical URLs elsewhere stay put.
const services = workspace.langium.likec4;
const { FqnIndex } = services.likec4;
const document = [...services.shared.workspace.LangiumDocuments.all].find(doc => doc.uri.fsPath === path);
if (!document) throw new Error('Platform model was not parsed');

function* descendants(node) {
  for (const [key, value] of Object.entries(node)) {
    if (key.startsWith('$')) continue;
    for (const child of Array.isArray(value) ? value : [value]) {
      if (child?.$container !== node) continue;
      yield child;
      yield* descendants(child);
    }
  }
}

function urlToken(node, url) {
  if (!node.content) return node.text === url ? node : undefined;
  for (const child of node.content) {
    const found = urlToken(child, url);
    if (found) return found;
  }
}

function elementRef(owner) {
  const element = owner.$type === 'ExtendElement' ? owner.element.el.ref : owner;
  return element?.$type === 'Element' ? FqnIndex.getFqn(element) : undefined;
}

const edits = [];
for (const node of descendants(document.parseResult.value)) {
  if (node.$type === 'LinkProperty') {
    const urls = replacements.get(elementRef(node.$container.$container));
    if (!urls || !Object.hasOwn(urls, node.value)) continue;
    const token = urlToken(node.$cstNode, node.value);
    if (!token) throw new Error(`Cannot locate LikeC4 link token: ${node.value}`);
    edits.push({ start: token.offset, end: token.end, value: urls[node.value] });
  }
  if (node.$type === 'MetadataAttribute' && node.key === 'evidenceStatus' && node.value) {
    const ref = elementRef(node.$container.$container.$container);
    if (!demote.has(ref)) continue;
    const values = node.value.values ?? [node.value];
    for (const entry of values) {
      // A value that exports as 'verified' has one nonblank line after dedenting and trimming.
      if ((entry.markdown ?? entry.text)?.trim() !== 'verified') continue;
      const token = entry.$cstNode;
      // The parser can decode escaped letters. Preserve the raw padding and quotes.
      const value = token.text.replace(/\\?v\\?e\\?r\\?i\\?f\\?i\\?e\\?d/, 'unknown');
      edits.push({ start: token.offset, end: token.end, value });
    }
  }
}

let source = document.textDocument.getText();
for (const { start, end, value } of edits.sort((left, right) => right.start - left.start)) {
  source = source.slice(0, start) + value + source.slice(end);
}
process.stdout.write(source);
