import type { InfluenceNetworkResponse, NetworkEdge, NetworkNode } from '../api/influence';

export function networkView(data: InfluenceNetworkResponse | null, types: Set<string>, year: number | null, limit: number) {
  const visible = (edge: NetworkEdge) => types.has(edge.type) &&
    (year == null || (edge.years?.length ? edge.years.some(y => y <= year) : edge.year == null || edge.year <= year));
  const center = data?.center;
  if (!center || !data?.direct) {
    return { nodes: data?.nodes ?? [], edges: data?.edges.filter(visible) ?? [], matching: [], shown: [] };
  }
  const matching = data.direct.filter(({ edge }) => visible(edge));
  const shown = matching.slice(0, limit);
  const nodes = new Map<string, NetworkNode>([[center.id, center]]);
  for (const { node } of shown) nodes.set(node.id, node);
  const edges = shown.map(row => row.edge);
  // Only attach a secondary link when its first hop is still on the canvas.
  const firstHop = new Set(nodes.keys());
  const directIds = new Set(data.direct.map(row => row.node.id));
  const candidates = new Map(data.nodes.map(n => [n.id, n]));
  for (const edge of data.edges) {
    if (!visible(edge) || edge.source === center.id || edge.target === center.id) continue;
    if (!firstHop.has(edge.source) && !firstHop.has(edge.target)) continue;
    const other = firstHop.has(edge.source) ? edge.target : edge.source;
    if (directIds.has(other) && !firstHop.has(other)) continue;
    const neighbor = candidates.get(other);
    if (neighbor) {
      nodes.set(other, neighbor);
      edges.push(edge);
    }
  }
  return { nodes: Array.from(nodes.values()), edges, matching, shown };
}
