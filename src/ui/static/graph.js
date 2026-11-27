// Live system graph (D3 force layout). Data: GET /topology (nodes, links) + SSE events (dots).
// Drill-down hook (phase 8): window.graph.addSubGraph(parentId, nodes, links) and window.graph.highlight(nodeId, on).
(function (root) {
  // Pure: SSE event -> [source, target] edge the dot travels, or null (unknown events are ignored).
  function edgeFor(kind, body) {
    if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { return null; } }
    body = body || {};
    const topic = body.topic || '', p = body.payload || {};
    if (kind === 'publish') {
      if (topic === 'request.new') return ['ui', 'bus'];
      if (topic === 'factory.create') return ['bus', 'factory'];
      if (topic.startsWith('work.') && topic.length > 5) return ['bus', topic.slice(5)];
      if (topic.startsWith('result.')) return ['bus', 'orchestrator'];
      if ((topic === 'agent.up' || topic === 'agent.down') && p.agent_id) return ['factory', p.agent_id];
    }
    return null;
  }
  // Pure: SSE event -> {id, on} for the orchestrator step sub-graph (step ids are prefixed 'step:'), or null.
  function stepFor(kind, body) {
    if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { return null; } }
    const p = body && body.payload;
    if (kind !== 'publish' || !body || body.topic !== 'event.orchestrator.step' || !p || !p.node) return null;
    if (p.phase !== 'start' && p.phase !== 'finish') return null;
    return { id: 'step:' + p.node, on: p.phase === 'start' };
  }
  // Steps of both orchestrator graphs (router: receive..create_agent, delivery: receive..fail); 'receive' is shared.
  const STEP_NODES = ['receive', 'plan', 'match', 'dispatch', 'create_agent', 'replay', 'deliver', 'result', 'park', 'fail'];
  const STEP_LINKS = [['receive', 'plan'], ['plan', 'match'], ['match', 'dispatch'], ['match', 'create_agent'],
    ['receive', 'replay'], ['replay', 'deliver'], ['deliver', 'result'], ['deliver', 'park'], ['deliver', 'fail']];
  root.edgeFor = edgeFor;
  if (typeof document === 'undefined') { if (typeof module !== 'undefined') module.exports = { edgeFor, stepFor }; return; }

  const svg = d3.select('#graph'), W = 640, H = 360;
  svg.attr('viewBox', [0, 0, W, H]);
  svg.append('defs').append('marker').attr('id', 'arrow').attr('viewBox', '0 -5 10 10').attr('refX', 22).attr('markerWidth', 6)
    .attr('markerHeight', 6).attr('orient', 'auto').append('path').attr('d', 'M0,-5L10,0L0,5').attr('fill', '#888');
  const gLinks = svg.append('g'), gNodes = svg.append('g'), gDots = svg.append('g');
  let nodes = [], links = [];
  const msgEdge = {};  // bus message id -> [src, tgt], so a dead event (which has no topic) can colour its edge
  const sim = d3.forceSimulation().force('link', d3.forceLink().id(d => d.id).distance(90))
    .force('charge', d3.forceManyBody().strength(-260)).force('center', d3.forceCenter(W / 2, H / 2)).on('tick', draw);
  const fill = n => n.status === 'down' ? '#bbb' : ({ ui: '#9cf', bus: '#fc6', orchestrator: '#9d9', factory: '#c9f' }[n.type] || '#fff');

  function draw() {
    gLinks.selectAll('line').attr('x1', d => d.source.x).attr('y1', d => d.source.y).attr('x2', d => d.target.x).attr('y2', d => d.target.y);
    gNodes.selectAll('g.node').attr('transform', d => `translate(${d.x},${d.y})`);
  }
  function render() {
    gLinks.selectAll('line').data(links, d => (d.source.id || d.source) + '>' + (d.target.id || d.target)).join('line')
      .attr('stroke', '#888').attr('marker-end', 'url(#arrow)');
    const g = gNodes.selectAll('g.node').data(nodes, d => d.id).join(e => {
      const n = e.append('g').attr('class', 'node');
      n.append('circle').attr('r', 16); n.append('text').attr('class', 'label').attr('y', 28).attr('text-anchor', 'middle').attr('font-size', 10);
      n.append('text').attr('class', 'down').attr('y', 4).attr('text-anchor', 'middle').attr('font-size', 8);
      n.append('text').attr('class', 'badge').attr('x', 14).attr('y', -12).attr('font-size', 10).attr('fill', '#c00');
      return n;
    });
    g.select('circle').attr('fill', fill).attr('stroke', d => d.kind === 'external' ? '#06c' : '#555')
      .attr('stroke-width', d => d.kind === 'external' ? 4 : 1.5).attr('stroke-dasharray', d => d.kind === 'external' ? '4 2' : null)
      .classed('active', d => d.active).attr('stroke', d => d.active ? '#e60' : (d.kind === 'external' ? '#06c' : '#555'));
    g.select('.label').text(d => (d.label || d.id).slice(0, 14));
    g.on('click', (ev, d) => { if (d.id === 'orchestrator') toggleSteps(); });
    g.select('.down').text(d => d.status === 'down' ? 'DOWN' : '');
    g.select('.badge').text(d => d.queued ? '\u2709' + d.queued : '');
    sim.nodes(nodes); sim.force('link').links(links); sim.alpha(0.6).restart();
  }
  async function refresh() {
    const t = await (await fetch('/topology')).json();
    const old = Object.fromEntries(nodes.map(n => [n.id, n]));
    const subN = nodes.filter(n => n.sub), subL = links.filter(l => l.sub);
    nodes = t.nodes.map(n => Object.assign(old[n.id] || {}, n)).concat(subN);
    links = t.links.map(l => Object.assign({}, l)).concat(subL);
    render();
  }
  // Dot along an edge; red for a dead letter. Dots on an edge touching a DOWN node are not sent (they park in the queue badge).
  function dot(edge, color) {
    const s = nodes.find(n => n.id === edge[0]), t = nodes.find(n => n.id === edge[1]);
    if (!s || !t || s.status === 'down' || t.status === 'down') return;
    gDots.append('circle').attr('r', 5).attr('fill', color || '#06c').attr('cx', s.x).attr('cy', s.y)
      .transition().duration(700).attr('cx', t.x).attr('cy', t.y).remove();
  }
  function pulse(id) {
    gNodes.selectAll('g.node').filter(d => d.id === id).select('circle').transition().duration(300).attr('r', 26).transition().duration(300).attr('r', 16)
      .transition().duration(300).attr('r', 26).transition().duration(300).attr('r', 16);
  }
  let timer = null;
  const later = () => { clearTimeout(timer); timer = setTimeout(refresh, 150); };
  function onEvent(e) {
    let body = e.body; if (typeof body === 'string') { try { body = JSON.parse(body); } catch (x) { body = {}; } }
    const step = stepFor(e.kind, body);
    if (step) { highlight(step.id, step.on); return; }
    const edge = edgeFor(e.kind, body);
    if (e.kind === 'publish' && edge) msgEdge[e.ref_id] = edge;
    if (e.kind === 'dead' && msgEdge[e.ref_id]) dot(msgEdge[e.ref_id], '#d00');
    else if (edge) dot(edge);
    if (e.kind === 'publish' && (body.topic === 'agent.up' || body.topic === 'agent.down' || body.topic === 'factory.create')) {
      later();
      if (body.topic === 'agent.up' && body.payload && body.payload.agent_id) setTimeout(() => pulse(body.payload.agent_id), 400);  // respawn / spawn pulse
    }
  }
  // Phase 8 hook: sub-graph under a node (e.g. orchestrator steps); highlight the active step.
  function addSubGraph(parent, subNodes, subLinks) {
    const p = nodes.find(n => n.id === parent) || {};
    nodes = nodes.filter(n => n.parent !== parent).concat(subNodes.map(n => Object.assign({ type: 'step', kind: 'sub', status: 'up', queued: 0, parent, sub: true, x: p.x, y: p.y }, n)));
    links = links.filter(l => l.parent !== parent).concat([{ source: parent, target: subNodes[0].id, parent, sub: true }],
      subLinks.map(l => Object.assign({ parent, sub: true }, l)));
    render();
  }
  function toggleSteps() {
    const open = nodes.some(n => n.parent === 'orchestrator');
    if (open) { nodes = nodes.filter(n => n.parent !== 'orchestrator'); links = links.filter(l => l.parent !== 'orchestrator'); render(); return; }
    addSubGraph('orchestrator', STEP_NODES.map(id => ({ id: 'step:' + id, label: id })), STEP_LINKS.map(([a, b]) => ({ source: 'step:' + a, target: 'step:' + b })));
  }
  function highlight(id, on) { const n = nodes.find(x => x.id === id); if (n) { n.active = on !== false; render(); } }
  root.graph = { refresh, onEvent, addSubGraph, highlight };
  refresh();
})(typeof window !== 'undefined' ? window : globalThis);
