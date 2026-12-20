import { test } from 'node:test';
import assert from 'node:assert/strict';
import { courseBranches, mindLayout, networkLayout } from '../../student/qianduan/yuanma/xueyuan/tupu_buju.ts';

const size = { width: 860, height: 480 };
const nodes = Array.from({ length: 68 }, (_, i) => ({
  id: String(i), name: `课程中的知识点 ${i}`, anchor: `s${i % 8}`, embedded: true, field: `分类 ${i % 3}`,
  section: `2.${i % 8}`, evidence: [{ title: `小节 ${i % 8}` }],
}));
const edges = nodes.slice(1).map((n, i) => ({ start: String(Math.floor(i / 3)), end: n.id, type: 'prerequisite' }));

test('paragraph-level links in the same section share a branch but retain separate sources', () => {
  const body = [0, 1].map(i => ({...nodes[i], embedded: false, section: '1.1', evidence: [{ title: '1.1 如何选择' }]}));
  const groups = courseBranches(body);
  assert.equal(groups.length, 1);
  assert.deepEqual(groups[0].nodes.map(n => n.anchor), ['s0', 's1']);
  assert.equal(mindLayout(groups, undefined, new Set(), size).limbs[0].leaves.length, 2);
});

test('mind branches keep selected knowledge visible and full expansion includes each id once', () => {
  const groups = courseBranches(nodes);
  assert.equal(groups.length, 8);
  for (const width of [294, 364, 724, 1200]) {
    const folded = mindLayout(groups, '67', new Set(), { ...size, width });
    assert.ok(folded.limbs.some(b => b.leaves.some(l => l.node.id === '67')));
    const open = mindLayout(groups, undefined, new Set(groups.map(g => g.id)), { ...size, width });
    const ids = open.limbs.flatMap(b => b.leaves.map(l => l.node.id));
    assert.deepEqual(ids.sort(), nodes.map(n => n.id).sort());
    assert.ok(open.limbs.every(l => l.y > 0 && l.y < open.height));
  }
});

test('focused graph and ordered paths preserve original directions, with no invented links', () => {
  const partial = networkLayout(nodes, edges, size, '1');
  assert.deepEqual(new Set(partial.byId.keys()), new Set(['0', '1', '4', '5', '6']));
  assert.ok(partial.links.every(e => edges.includes(e) && [e.start, e.end].includes('1')));
  assert.equal(partial.byId.get('1').x, size.width / 2);
  const path = networkLayout(nodes, edges, size, undefined, ['5', '1', '0']);
  assert.deepEqual(path.points.map(p => p.node.id), ['5', '1', '0']);
  assert.equal(path.links[0].start, '0');
  assert.equal(networkLayout(nodes, [], size, '4').points.length, 1);
});

test('relationship layout is stable and labels do not cover neighboring nodes', () => {
  for (const width of [294, 550, 884]) {
    const graph = networkLayout(nodes, edges, { ...size, width });
    assert.equal(graph.points.length, nodes.length);
    assert.deepEqual(graph.links, edges);
    assert.deepEqual(graph.points, networkLayout(nodes, edges, { ...size, width }).points);
    graph.points.forEach((a, i) => {
      assert.ok(a.x >= a.label / 2 && a.x + a.label / 2 <= graph.width && a.y + a.r + 27 <= graph.height);
      for (const b of graph.points.slice(0, i)) {
        assert.ok(Math.abs(a.x - b.x) >= (a.label + b.label) / 2 || Math.abs(a.y - b.y) >= a.r + b.r + 30);
      }
    });
  }
});
