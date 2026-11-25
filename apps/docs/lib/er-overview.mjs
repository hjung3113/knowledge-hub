export function erOverview(chart) {
  if (!/^erDiagram\r?\n[ \t]*%% atlas: er-overview[ \t]*\r?\n/.test(chart)) return;

  // Keep each entity alias and relationship cardinality. The detail chart
  // retains the attribute rows and the foreign-key names on its edges.
  return chart
    .replace(/^erDiagram\r?\n/, 'erDiagram\n    direction LR\n')
    .replace(/[ \t]+\{[ \t]*\r?\n[\s\S]*?^[ \t]*\}[ \t]*\r?$/gm, '')
    .replace(/^([ \t]*\w+[ \t]+[|o{}.-]+[ \t]+\w+[ \t]*:)[ \t]*[^\r\n]+/gm, '$1 ""');
}
