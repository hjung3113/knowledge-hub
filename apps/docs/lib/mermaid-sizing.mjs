export const databaseErFontSize = 16;
export const databaseErMinScale = 14 / databaseErFontSize;

/**
 * @param {{width: number, height: number}} diagram
 * @param {{width: number, height: number}} viewport
 */
export function fitDiagram(diagram, viewport) {
  if (!viewport.width || !viewport.height) return 1;
  return Math.min(2, viewport.width / diagram.width, viewport.height / diagram.height);
}
