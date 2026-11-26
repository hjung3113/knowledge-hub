import { dirname } from 'node:path';
import { LikeC4 } from 'likec4';

const path = process.argv[2];
// Read stdin as a stream: readFileSync(0) fails with EAGAIN on a non-blocking pipe
// once the map spans more than one chunk.
process.stdin.setEncoding('utf8');
let input = '';
for await (const chunk of process.stdin) input += chunk;
const replacements = new Map(Object.entries(JSON.parse(input)));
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

const edits = [];
for (const link of descendants(document.parseResult.value)) {
  if (link.$type !== 'LinkProperty') continue;
  const owner = link.$container.$container;
  const element = owner.$type === 'ExtendElement' ? owner.element.el.ref : owner;
  if (element?.$type !== 'Element') continue;
  const urls = replacements.get(FqnIndex.getFqn(element));
  if (!urls || !Object.hasOwn(urls, link.value)) continue;
  const token = urlToken(link.$cstNode, link.value);
  if (!token) throw new Error(`Cannot locate LikeC4 link token: ${link.value}`);
  edits.push({ start: token.offset, end: token.end, url: urls[link.value] });
}

let source = document.textDocument.getText();
for (const { start, end, url } of edits.sort((left, right) => right.start - left.start)) {
  source = source.slice(0, start) + url + source.slice(end);
}
process.stdout.write(source);
