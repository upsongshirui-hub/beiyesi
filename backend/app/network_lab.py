"""Small undirected simple networks for teaching; no financial contagion claims."""
from collections import deque
import math

TEMPLATES = {'network-structure-lab-v1', 'network-models-lab-v1'}
FIELDS = {'n', 'edges', 'model', 'probability', 'neighbors', 'attachment', 'seed', 'removed_node'}

def validate(params):
    if not isinstance(params, dict):
        return ['network params must be an object']
    errors = []
    if set(params) - FIELDS:
        errors.append('unsupported network parameters')
    def integer(value, low, high):
        return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
    n = params.get('n', 12)
    if not integer(n, 3, 40):
        return errors + ['network n must be an integer from 3 to 40']
    if params.get('model', 'manual') not in {'manual', 'er', 'ws', 'ba'}:
        errors.append('model must be manual, er, ws or ba')
    p = params.get('probability', .15)
    if not isinstance(p, (int, float)) or isinstance(p, bool) or not math.isfinite(p) or not 0 <= p <= 1:
        errors.append('probability must be within 0..1')
    k = params.get('neighbors', 2)
    if not integer(k, 2, n - 1) or k % 2:
        errors.append('neighbors must be even, at least 2, and smaller than n')
    if not integer(params.get('attachment', 2), 1, n - 1):
        errors.append('attachment must be between 1 and n-1')
    if not integer(params.get('seed', 42), 0, 4294967295):
        errors.append('seed must be a 32-bit unsigned integer')
    if not integer(params.get('removed_node', -1), -1, n - 1):
        errors.append('removed_node must be -1 or a valid node index')
    edges = params.get('edges', [])
    if not isinstance(edges, list) or len(edges) > 780:
        return errors + ['edges must contain at most 780 pairs']
    seen = set()
    for edge in edges:
        if not isinstance(edge, list) or len(edge) != 2 or not all(integer(x, 0, n - 1) for x in edge) or edge[0] == edge[1]:
            errors.append('each edge must join two distinct integer node indices')
            break
        pair = tuple(sorted(edge))
        if pair in seen:
            errors.append('duplicate edges are not allowed')
            break
        seen.add(pair)
    return errors

def network(params):
    errors = validate(params)
    if errors:
        raise ValueError('; '.join(errors))
    n, model = params.get('n', 12), params.get('model', 'manual')
    seed = params.get('seed', 42)
    def random():
        nonlocal seed
        seed = (1664525 * seed + 1013904223) & 0xffffffff
        return seed / 4294967296
    edges = set()
    def add(a, b):
        edges.add(tuple(sorted((a, b))))
    p = params.get('probability', .15)
    if model == 'manual':
        for a, b in params.get('edges', []):
            add(a, b)
    elif model == 'er':
        for a in range(n):
            for b in range(a + 1, n):
                if random() < p:
                    add(a, b)
    elif model == 'ws':
        k = params.get('neighbors', 2)
        for d in range(1, k // 2 + 1):
            for a in range(n):
                add(a, (a + d) % n)
        for d in range(1, k // 2 + 1):
            for a in range(n):
                b = (a + d) % n
                if random() < p:
                    choices = [v for v in range(n) if v != a and tuple(sorted((a, v))) not in edges]
                    if choices:
                        target = choices[int(random() * len(choices))]
                        edges.remove(tuple(sorted((a, b))))
                        add(a, target)
    else:
        m = params.get('attachment', 2)
        for b in range(1, m + 1):
            add(0, b)
        for node in range(m + 1, n):
            degrees = [sum(v in edge for edge in edges) for v in range(node)]
            selected = set()
            while len(selected) < m:
                target, cumulative = random() * sum(degrees), 0
                for v, degree in enumerate(degrees):
                    cumulative += degree
                    if target < cumulative:
                        selected.add(v)
                        break
            for v in sorted(selected):
                add(node, v)
    removed = params.get('removed_node', -1)
    all_edges = [list(pair) for pair in sorted(edges)]
    edges = {pair for pair in edges if removed not in pair}
    nodes = [v for v in range(n) if v != removed]
    adj = {v: set() for v in nodes}
    for a, b in edges:
        adj[a].add(b); adj[b].add(a)
    components, unseen = [], set(nodes)
    while unseen:
        queue, component = deque([min(unseen)]), []
        unseen.remove(queue[0])
        while queue:
            a = queue.popleft(); component.append(a)
            for b in sorted(adj[a]):
                if b in unseen:
                    unseen.remove(b); queue.append(b)
        components.append(sorted(component))
    components.sort(key=lambda c: (-len(c), c[0]))
    largest = components[0]
    total_distance = 0
    for start in largest:
        distances, queue = {start: 0}, deque([start])
        while queue:
            a = queue.popleft()
            for b in adj[a]:
                if b not in distances:
                    distances[b] = distances[a] + 1; queue.append(b)
        total_distance += sum(distances.values())
    clustering = []
    for v in nodes:
        neighbors = sorted(adj[v]); k = len(neighbors)
        pairs = sum(b in adj[a] for i, a in enumerate(neighbors) for b in neighbors[i + 1:])
        clustering.append(2 * pairs / (k * (k - 1)) if k > 1 else 0)
    count = len(nodes)
    return {'n': n, 'active_nodes': count, 'model': model, 'edges': [list(pair) for pair in sorted(edges)],
            'original_edges': all_edges, 'edge_count': len(edges),
            'degrees': [len(adj[v]) if v in adj else None for v in range(n)],
            'average_degree': 2 * len(edges) / count, 'density': 2 * len(edges) / (count * (count - 1)),
            'clustering': sum(clustering) / count, 'components': len(components), 'largest_component': len(largest),
            'path_length_largest': total_distance / (len(largest) * (len(largest) - 1)) if len(largest) > 1 else 0,
            'removed_node': removed, 'matrix': [[int(tuple(sorted((a,b))) in edges) if a != b else 0 for b in range(n)] for a in range(n)]}
