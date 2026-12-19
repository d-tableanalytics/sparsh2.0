import { slug } from '../tpscKit';

/* Pure operations on a TPSC draft ({verticals, metrics, nodes, rules}). Every function returns
   a NEW draft; none mutates its input. The server validates the result (tpsc_engine
   .validate_config + company checks); these only keep the editor's edits coherent. */

export const newId = () => `v_${Math.random().toString(36).slice(2, 10)}`;

export const parentOf = (draft, key) => (draft.nodes || []).find((n) => (n.children || []).includes(key))?.key || null;

export const uniqueKey = (draft, base) => {
  const taken = new Set([...(draft.metrics || []).map((m) => m.key), ...(draft.nodes || []).map((n) => n.key)]);
  let k = (slug(base) || 'item').replace(/^[^a-z]+/, '') || 'item';
  if (!/^[a-z]/.test(k)) k = `m_${k}`;
  k = k.slice(0, 60);
  let out = k;
  let i = 2;
  while (taken.has(out)) { out = `${k}_${i}`; i += 1; }
  return out;
};

const withoutChild = (nodes, key) => nodes.map((n) => {
  if (!(n.children || []).includes(key)) return n;
  const weights = { ...(n.weights || {}) };
  delete weights[key];
  return { ...n, children: n.children.filter((c) => c !== key), weights };
});

/** Put `key` under `nodeKey` (removing it from its current parent). `before` places it ahead
    of the first child matching the predicate (used to keep departments above the commons). */
export const moveTo = (draft, key, nodeKey, before = null) => {
  let nodes = withoutChild(draft.nodes || [], key);
  if (nodeKey) {
    nodes = nodes.map((n) => {
      if (n.key !== nodeKey) return n;
      const children = [...(n.children || [])];
      const at = before ? children.findIndex(before) : -1;
      children.splice(at >= 0 ? at : children.length, 0, key);
      return { ...n, children };
    });
  }
  return { ...draft, nodes };
};

export const updateVertical = (draft, id, patch) => ({
  ...draft, verticals: draft.verticals.map((v) => (v.id === id ? { ...v, ...patch } : v)),
});

export const addVertical = (draft) => {
  const n = (draft.verticals || []).length + 1;
  return {
    ...draft,
    verticals: [...(draft.verticals || []), {
      id: newId(), code: `V${n}`, name: `Vertical ${n}`, order: n - 1, active: true, department_ids: [],
    }],
  };
};

/** Removing a vertical also drops it from every metric's applies_to list. */
export const removeVertical = (draft, id) => ({
  ...draft,
  verticals: draft.verticals.filter((v) => v.id !== id),
  metrics: draft.metrics.map((m) => (Array.isArray(m.applies_to)
    ? { ...m, applies_to: m.applies_to.filter((a) => a !== id) } : m)),
});

export const updateMetric = (draft, key, patch) => ({
  ...draft, metrics: draft.metrics.map((m) => (m.key === key ? { ...m, ...patch } : m)),
});

export const blankMetric = (key, label) => ({
  key, label, scope: 'vertical', department_id: null, applies_to: 'all', value_type: 'percent',
  max: 100, weight: 1, cap: true, source: { type: 'manual', params: {} }, entry_user_ids: [],
  required: false, order: 0, active: true,
});

export const addMetric = (draft, label, nodeKey) => {
  const key = uniqueKey(draft, label);
  const order = Math.max(0, ...(draft.metrics || []).map((m) => Number(m.order) || 0)) + 10;
  const next = { ...draft, metrics: [...(draft.metrics || []), { ...blankMetric(key, label), order }] };
  return { draft: nodeKey ? moveTo(next, key, nodeKey) : next, key };
};

/** A department score (0–100, manual) for the verticals that contain the department, placed
    in `nodeKey` ahead of the common support functions — the server's add_department_metric. */
export const addDepartmentMetric = (draft, dept, nodeKey = 'other') => {
  const key = uniqueKey(draft, `dept_${dept.name}`);
  const verticals = (draft.verticals || []).filter((v) => (v.department_ids || []).includes(dept.id)).map((v) => v.id);
  const deptOrders = (draft.metrics || []).filter((m) => m.key.startsWith('dept_')).map((m) => Number(m.order) || 0);
  const metric = {
    ...blankMetric(key, dept.name), department_id: dept.id,
    applies_to: verticals.length ? verticals : 'all',
    order: deptOrders.length ? Math.max(...deptOrders) + 10 : 200,
  };
  const next = { ...draft, metrics: [...(draft.metrics || []), metric] };
  const target = (draft.nodes || []).some((n) => n.key === nodeKey) ? nodeKey : null;
  return { draft: moveTo(next, key, target, (c) => c.startsWith('drm_')), key, verticals };
};

export const removeMetric = (draft, key) => ({
  ...draft,
  metrics: draft.metrics.filter((m) => m.key !== key),
  nodes: withoutChild(draft.nodes || [], key),
  rules: { ...draft.rules, flat_rows: (draft.rules?.flat_rows || []).filter((f) => f.key !== key) },
});

export const updateNode = (draft, key, patch) => ({
  ...draft, nodes: draft.nodes.map((n) => (n.key === key ? { ...n, ...patch } : n)),
});

export const addNode = (draft, label) => {
  const key = uniqueKey(draft, label);
  return {
    draft: { ...draft, nodes: [...(draft.nodes || []), { key, label, method: 'average', children: [], weights: {}, na_policy: 'skip' }] },
    key,
  };
};

/** Delete a node; its children are left unplaced (the server warns about them). */
export const removeNode = (draft, key) => ({
  ...draft,
  nodes: withoutChild((draft.nodes || []).filter((n) => n.key !== key), key),
  rules: {
    ...draft.rules,
    flat_rows: (draft.rules?.flat_rows || []).filter((f) => f.key !== key),
    root: draft.rules?.root === key ? '' : draft.rules?.root,
  },
});

export const moveChild = (draft, nodeKey, index, delta) => updateNode(draft, nodeKey, {
  children: (() => {
    const c = [...(draft.nodes.find((n) => n.key === nodeKey)?.children || [])];
    const j = index + delta;
    if (j < 0 || j >= c.length) return c;
    [c[index], c[j]] = [c[j], c[index]];
    return c;
  })(),
});

/** Keys not placed in any node (and not the root) — what "Add to this score" can offer. */
export const unplaced = (draft) => {
  const placed = new Set((draft.nodes || []).flatMap((n) => n.children || []));
  return [
    ...(draft.metrics || []).filter((m) => !placed.has(m.key)).map((m) => ({ key: m.key, label: m.label, kind: 'metric' })),
    ...(draft.nodes || []).filter((n) => !placed.has(n.key) && n.key !== draft.rules?.root)
      .map((n) => ({ key: n.key, label: n.label, kind: 'node' })),
  ];
};

export const labelOf = (draft, key) => (draft.metrics || []).find((m) => m.key === key)?.label
  || (draft.nodes || []).find((n) => n.key === key)?.label || key;

/** A one-line reading of a node's formula, for the tree editor. */
export const formulaText = (draft, node) => {
  const names = (node.children || []).map((c) => labelOf(draft, c));
  if (!names.length) return 'No inputs yet';
  if (node.method === 'sum_over_max') return `(${names.join(' + ')}) ÷ total max × 100`;
  if (node.method === 'weighted_average') {
    const w = node.weights || {};
    return `weighted average of ${(node.children || []).map((c) => `${labelOf(draft, c)} ×${w[c] ?? 1}`).join(', ')}`;
  }
  return `average of ${names.join(', ')}`;
};

/** The structure the server expects from PUT /tpsc/config/draft. */
export const toPayload = (draft, note, expectedUpdatedAt) => ({
  verticals: draft.verticals || [],
  metrics: draft.metrics || [],
  nodes: draft.nodes || [],
  rules: draft.rules || {},
  note: note || null,
  expected_updated_at: expectedUpdatedAt || null,
});

export const structureOf = (d) => JSON.stringify({
  verticals: d?.verticals || [], metrics: d?.metrics || [], nodes: d?.nodes || [], rules: d?.rules || {},
});
