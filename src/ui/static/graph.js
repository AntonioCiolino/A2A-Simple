// Live system graph (D3). Layout: the bus is a bar; producers sit above it, agents below, every component taps onto it. Data: GET /topology (nodes, links) + SSE events (dots).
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
      if (topic.startsWith('result.')) return ['bus', 'ui'];  // the UI consumes results
      if ((topic === 'agent.up' || topic === 'agent.down') && p.agent_id) return ['factory', p.agent_id];
    }
    return null;
  }
  // Pure: SSE event -> every hop the message makes, in order. The orchestrator reads request.new from the bus and is the
  // one that publishes work.* and factory.create, so those hops pass through it (edgeFor keeps only the last hop).
  function pathFor(kind, body) {
    const edge = edgeFor(kind, body);
    if (!edge) return null;
    if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { return null; } }
    const topic = (body && body.topic) || '';
    if (topic === 'request.new') return [['ui', 'bus'], ['bus', 'orchestrator']];
    if (topic === 'factory.create' || (topic.startsWith('work.') && topic.length > 5) || topic.startsWith('result.')) return [['orchestrator', 'bus'], edge];
    return [edge];
  }
  // Pure: a "plan" event (the orchestrator asked its planner(s)) -> [[from, to, label], ...] in order.
  function planHops(body) {
    if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { return []; } }
    const b = body || {}, pct = x => x == null ? '' : ' ' + Math.round(x * 100) + '%';
    if (b.planner === 'cascade') {
      const l = b.laya || {}, hops = [['orchestrator', 'laya', 'laya: ' + (l.error ? 'down' : (l.choice || 'none') + pct(l.confidence))]];
      if (b.decided_by === 'openai') hops.push(['orchestrator', 'openai', 'openai: ' + ((b.backup || {}).choice || 'none')]);
      return hops;
    }
    if (b.planner === 'openai') return [['orchestrator', 'openai', 'openai: ' + (b.choice || 'none')]];
    if (b.choice != null || b.scores) return [['orchestrator', 'laya', 'laya: ' + (b.choice || (b.chosen || [])[0] || 'none') + pct(b.confidence)]];
    return [];
  }
  // Pure: SSE event -> short text shown on the travelling dot.
  function labelFor(kind, body) {
    if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { return ''; } }
    body = body || {};
    const topic = body.topic || '', p = body.payload || {};
    const clip = t => { t = String(t == null ? '' : t); return t.length > 28 ? t.slice(0, 27) + '\u2026' : t; };
    if (kind === 'dead') return 'dead letter';
    if (topic === 'request.new') return clip(p.text);
    if (topic === 'factory.create') return 'create: ' + clip(p.goal_prompt || p.text);
    if (topic.startsWith('work.')) return clip(p.text || p.skill || topic);
    if (topic.startsWith('result.')) return ({ rejected: 'declined: ', input_required: 'asks: ' }[p.status] || 'result: ') + clip(p.text || p.status || '');
    if (topic === 'agent.up') return 'agent up';
    if (topic === 'agent.down') return 'agent down';
    return clip(topic);
  }
  // Pure: an "a2a" event (an agent's A2A server started or finished a task) between two agents -> one dot, drawn
  // straight from agent to agent because agent-to-agent calls do not use the bus. `nodes` carry their agent type in
  // `name`. Calls from the orchestrator are already drawn by the work/result hops, so they give null.
  // -> {from, to, label, color} or null.
  function a2aHop(body, nodes) {
    if (typeof body === 'string') { try { body = JSON.parse(body); } catch (e) { return null; } }
    const b = body || {};
    if (!b.caller || b.caller === 'orchestrator' || !b.agent) return null;
    const byName = name => (nodes.find(n => n.type === 'agent' && n.name === name && n.status !== 'down') || {}).id;
    const caller = byName(b.caller), agent = byName(b.agent);
    if (!caller || !agent) return null;
    const clip = t => { t = String(t == null ? '' : t); return t.length > 26 ? t.slice(0, 25) + '\u2026' : t; };
    if (b.phase === 'start') return { from: caller, to: agent, label: 'A2A ' + b.agent + ': ' + clip(b.text), color: '#36c9c6' };
    const color = { completed: '#4fd18b', rejected: '#e0b252', input_required: '#7fb2ff' }[b.state] || '#d00';
    return { from: agent, to: caller, label: 'A2A ' + (b.state || 'done') + ': ' + clip(b.text), color };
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
  root.edgeFor = edgeFor; root.labelFor = labelFor; root.pathFor = pathFor; root.planHops = planHops; root.a2aHop = a2aHop;
  if (typeof document === 'undefined') { if (typeof module !== 'undefined') module.exports = { edgeFor, pathFor, planHops, stepFor, labelFor, a2aHop }; return; }

  const svg = d3.select('#graph');
  let W = 640, H = 360;
  const BAR = { x1: 0, x2: 0, y: 0 };  // the bus, drawn as a horizontal bar
  function fit() {  // graph fills its pane; keep the viewBox equal to the pixel size
    const r = svg.node().getBoundingClientRect();
    if (!r.width || !r.height) return;
    W = r.width; H = r.height; svg.attr('viewBox', [0, 0, W, H]);
    if (typeof sim !== 'undefined') { layout(); sim.alpha(0.3).restart(); }
  }
  svg.attr('viewBox', [0, 0, W, H]);
  const defs = svg.append('defs');
  for (const [id, refX] of [['arrow', 22], ['arrowsm', 17]])
    defs.append('marker').attr('id', id).attr('viewBox', '0 -5 10 10').attr('refX', refX).attr('markerWidth', 6)
      .attr('markerHeight', 6).attr('orient', 'auto').append('path').attr('d', 'M0,-5L10,0L0,5').attr('fill', '#888');
  const world = svg.append('g');  // pan (drag the background) and zoom (wheel / pinch) move this group
  const gLinks = world.append('g'), gNodes = world.append('g'), gDots = world.append('g');
  const zoom = d3.zoom().scaleExtent([0.3, 3]).filter(ev => !ev.target.closest('g.node') && (!ev.button || ev.type === 'wheel'))
    .on('zoom', ev => world.attr('transform', ev.transform));
  svg.call(zoom).on('dblclick.zoom', null).style('cursor', 'move');
  root.resetView = () => svg.transition().duration(400).call(zoom.transform, d3.zoomIdentity);
  let nodes = [], links = [], planners = [];  // planners (laya, openai) live inside the orchestrator, shown when it is opened
  const workedBy = {};  // request message_id -> agent that got the work, so its result starts at that agent
  const msgEdge = {};  // bus message id -> [consumer, producer], so a dead event (which has no topic) knows where it died
  const sim = d3.forceSimulation().force('link', d3.forceLink().id(d => d.id).distance(90).strength(0)).on('tick', draw);
  // Inside the opened orchestrator (column, row): router chain on top, delivery chain below, planners above `plan`.
  const STEP_POS = { receive: [0, 0], plan: [1, -1], match: [2, -1], dispatch: [3, -1.5], create_agent: [3, -0.5],
    replay: [1, 1], deliver: [2, 1], result: [3, 0.5], park: [3, 1], fail: [3, 1.5], laya: [0.6, -2.4], openai: [1.6, -2.4] };
  const DX = 95, DY = 46;
  const isOpen = () => nodes.some(n => n.sub);
  // Producers (UI, orchestrator, factory) above the bar, agents below it.
  function layout() {
    const put = (n, x, y) => { if (n) n.home = [x, y]; };
    const by = id => nodes.find(n => n.id === id), open = isOpen();
    BAR.x1 = W * 0.03; BAR.x2 = W * 0.97; BAR.y = H * (open ? 0.64 : 0.58);
    const topY = H * (open ? 0.4 : 0.3), ox = W * (open ? 0.2 : 0.3);
    put(by('bus'), W / 2, BAR.y);
    put(by('ui'), W * 0.07, topY);
    put(by('orchestrator'), ox, topY);
    nodes.filter(n => n.sub).forEach((c, k) => {
      const [col, row] = STEP_POS[c.label] || [k % 4, Math.floor(k / 4)];
      put(c, ox + 60 + col * DX, topY + row * DY);
    });
    put(by('factory'), open ? Math.min(W * 0.93, ox + 60 + 3 * DX + 130) : W * 0.62, topY);
    const agents = nodes.filter(n => n.type === 'agent').sort((a, b) => a.id < b.id ? -1 : 1);
    agents.forEach((n, i) => put(n, W * (0.1 + 0.8 * (agents.length === 1 ? 0.5 : i / (agents.length - 1))), H * 0.85));
    glide();
  }
  // Ease every unpinned node from where it is to its slot, so opening or closing a node visibly rearranges the graph.
  let gliding = null;
  function glide() {
    const movers = nodes.filter(n => n.home && !n.pinned);
    movers.forEach(n => { n.sx = n.x == null ? n.home[0] : n.x; n.sy = n.y == null ? n.home[1] : n.y; });
    if (gliding) gliding.stop();
    sim.alphaTarget(0.1).restart();
    gliding = d3.timer(el => {
      const k = d3.easeCubicInOut(Math.min(1, el / 450));
      movers.forEach(n => { if (!n.pinned) { n.fx = n.sx + (n.home[0] - n.sx) * k; n.fy = n.sy + (n.home[1] - n.sy) * k; } });
      if (el >= 450) { gliding.stop(); sim.alphaTarget(0); }
    });
  }
  const fill = n => n.status === 'down' ? '#bbb' : ({ ui: '#9cf', bus: '#fc6', orchestrator: '#9d9', factory: '#c9f', planner: '#b48cff' }[n.type] || '#fff');
  const sid = d => d.source.id || d.source, tid = d => d.target.id || d.target;
  // A link touching the bus is a tap: a vertical line from the component to the bar.
  function ends(d) {
    const s = d.source, t = d.target;
    if (sid(d) === 'bus') return [t.x, BAR.y, t.x, t.y];
    if (tid(d) === 'bus') return [s.x, s.y, s.x, BAR.y];
    return [s.x, s.y, t.x, t.y];
  }
  function draw() {
    gLinks.selectAll('line').each(function (d) { const [a, b, c, e] = ends(d); d3.select(this).attr('x1', a).attr('y1', b).attr('x2', c).attr('y2', e); });
    gNodes.selectAll('g.node').attr('transform', d => `translate(${d.x},${d.y})`);
    gNodes.selectAll('rect.bar').attr('x', d => BAR.x1 - d.x).attr('width', BAR.x2 - BAR.x1);
  }
  function render() {
    gLinks.selectAll('line').data(links, d => sid(d) + '>' + tid(d)).join('line')
      .attr('stroke', '#888').attr('marker-end', d => tid(d) === 'bus' ? null : d.sub ? 'url(#arrowsm)' : 'url(#arrow)')
      .attr('stroke-opacity', d => sid(d) === 'factory' ? 0.18 : 0.9)
      .attr('stroke-dasharray', d => sid(d) === 'factory' ? '3 4' : null);
    const g = gNodes.selectAll('g.node').data(nodes, d => d.id).join(e => {
      const n = e.append('g').attr('class', 'node');
      n.each(function (d) {
        const me = d3.select(this);
        if (d.id === 'bus') me.append('rect').attr('class', 'bar').attr('y', -8).attr('height', 16).attr('rx', 8);
        else me.append('circle').attr('r', d.sub ? 9 : 16);
      });
      n.append('text').attr('class', 'label').attr('text-anchor', 'middle').attr('font-size', 10);
      n.append('text').attr('class', 'down').attr('y', 4).attr('text-anchor', 'middle').attr('font-size', 8);
      n.append('text').attr('class', 'badge').attr('x', 14).attr('y', -12).attr('font-size', 10).attr('fill', '#c00');
      n.append('title');  // hover: what this node is (name + description)
      return n;
    });
    g.select('title').text(d => [d.name && d.name !== d.id ? `${d.name} (${d.id})` : d.id,
      d.description, ({ core: 'core: started at boot, other agents use it', managed: 'managed: started by the factory on demand', 'add-on': 'add-on: runs in its own process' })[d.home] || '',
      d.status === 'down' ? 'DOWN' : ''].filter(Boolean).join('\n'));
    // Drag a node to place it; it stays pinned where dropped. Double-click releases it. The bus bar stays put.
    g.call(d3.drag().filter((ev, d) => d.id !== 'bus')
      .on('start', (ev, d) => { ev.sourceEvent && ev.sourceEvent.stopPropagation(); if (!ev.active) sim.alphaTarget(0.3).restart(); d.fx = d.x; d.fy = d.y; })
      .on('drag', (ev, d) => { d.fx = ev.x; d.fy = ev.y; })
      .on('end', (ev, d) => { d.pinned = true; if (!ev.active) sim.alphaTarget(0); }))
      .on('dblclick', (ev, d) => { d.pinned = false; d.fx = d.fy = null; layout(); sim.alpha(0.3).restart(); })
      .style('cursor', d => d.id === 'bus' ? 'default' : d.id === 'orchestrator' ? 'pointer' : 'grab');
    g.select('rect.bar').attr('fill', fill).attr('stroke', '#a87d2a');
    g.select('circle').attr('fill', fill)
      .attr('stroke-width', d => d.kind === 'external' ? 4 : 1.5).attr('stroke-dasharray', d => d.kind === 'external' ? '4 2' : null)
      .attr('stroke', d => d.active ? '#e60' : (d.kind === 'external' ? '#06c' : '#555'));
    g.select('.label')
      .text(d => d.id === 'orchestrator' ? 'orchestrator ' + (isOpen() ? '\u25BE' : '\u25B8') : (d.label || d.id).slice(0, 14))
      .attr('y', d => d.id === 'bus' ? 26 : d.sub ? 21 : 28);
    g.on('click', (ev, d) => { if (d.id === 'orchestrator') toggleSteps(); });
    g.select('.down').text(d => d.status === 'down' ? 'DOWN' : '');
    g.select('.badge').text(d => d.queued ? '\u2709' + d.queued : '');
    layout(); sim.nodes(nodes); sim.force('link').links(links); sim.alpha(0.6).restart();
  }
  fit(); new ResizeObserver(fit).observe(svg.node().parentNode);  // also fires when the side panel opens or closes
  root.fitGraph = fit;
  async function refresh() {
    const t = await (await fetch('/topology')).json();
    planners = t.nodes.filter(n => n.type === 'planner').map(n => n.id);
    const old = Object.fromEntries(nodes.map(n => [n.id, n]));
    const subN = nodes.filter(n => n.sub), subL = links.filter(l => l.sub);
    nodes = t.nodes.filter(n => n.type !== 'planner').map(n => Object.assign(old[n.id] || {}, n)).concat(subN);
    links = t.links.filter(l => !planners.includes(l.target)).map(l => Object.assign({}, l)).concat(subL);
    render();
  }
  // Animations play one after another, so hops read in order even when events arrive in one batch.
  let nextFree = 0;
  function schedule(ms, fn) {
    const now = Date.now();
    if (nextFree - now > 20000) nextFree = now;  // do not lag far behind under load
    const at = Math.max(now, nextFree); nextFree = at + ms + 300;
    setTimeout(fn, at - now);
  }
  // Points a dot passes through: a hop via the bus goes down to the bar, along it, and up to the next component.
  function waypoints(ns) {
    const pts = [];
    ns.forEach((n, i) => {
      if (n.id !== 'bus') { pts.push([n.x, n.y]); return; }
      if (ns[i - 1]) pts.push([ns[i - 1].x, BAR.y]);
      if (ns[i + 1]) pts.push([ns[i + 1].x, BAR.y]);
    });
    return pts;
  }
  function along(pts, t) {
    const seg = pts.slice(1).map((p, i) => Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]));
    let d = t * (d3.sum(seg) || 1);
    for (let i = 0; i < seg.length; i++) {
      if (d <= seg[i] || i === seg.length - 1) {
        const k = seg[i] ? Math.min(1, d / seg[i]) : 1;
        return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * k, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * k];
      }
      d -= seg[i];
    }
    return pts[pts.length - 1];
  }
  // A dot along a route of node ids; red for a dead letter. Not sent when a node on the route is DOWN (it parks in the badge).
  const inside = id => id === 'orchestrator' || String(id).startsWith('step:') || String(id).startsWith('plan:');
  function dot(route, color, label) {
    // Hops inside the orchestrator (steps, planners) play at double speed; they are not network hops.
    const ms = (1600 + 700 * (route.length - 1)) / (route.every(inside) ? 2 : 1);
    schedule(ms, () => {
      const ns = route.map(id => nodes.find(n => n.id === id));
      if (ns.some(n => !n || n.status === 'down')) return;
      const pts = waypoints(ns);
      if (pts.length < 2) return;
      const g = gDots.append('g').attr('transform', `translate(${pts[0][0]},${pts[0][1]})`);
      g.append('circle').attr('r', 6).attr('fill', color || '#5b8cff');
      if (label) g.append('text').attr('y', -11).attr('text-anchor', 'middle').attr('font-size', 13).attr('class', 'dotlabel').text(label);
      g.transition().duration(ms).ease(d3.easeLinear)
        .attrTween('transform', () => t => { const [x, y] = along(pts, t); return `translate(${x},${y})`; }).remove();
    });
  }
  // Text that rises from a node and fades: the planner's answer while the orchestrator is collapsed.
  function say(id, text, color) {
    schedule(800, () => {  // internal to the orchestrator: double speed
      const n = nodes.find(x => x.id === id);
      if (!n) return;
      gDots.append('text').attr('class', 'dotlabel').attr('text-anchor', 'middle').attr('font-size', 13).attr('x', n.x).attr('y', n.y - 24)
        .style('fill', color || null).text(text).transition().duration(800).attr('y', n.y - 50).style('opacity', 0).remove();
    });
  }
  function pulse(id) {
    gNodes.selectAll('g.node').filter(d => d.id === id).select('circle').transition().duration(300).attr('r', 26).transition().duration(300).attr('r', 16)
      .transition().duration(300).attr('r', 26).transition().duration(300).attr('r', 16);
  }
  let timer = null;
  const later = () => { clearTimeout(timer); timer = setTimeout(refresh, 150); };
  const routeOf = hops => [hops[0][0], ...hops.map(h => h[1])];  // [[a,b],[b,c]] -> [a,b,c]
  function onEvent(e) {
    let body = e.body; if (typeof body === 'string') { try { body = JSON.parse(body); } catch (x) { body = {}; } }
    if (e.kind === 'a2a') {  // agent to agent over A2A: a straight dot between the two agents, no bus
      const hop = a2aHop(body, nodes);
      if (hop) dot([hop.from, hop.to], hop.color, hop.label);
      return;
    }
    if (e.kind === 'plan') {  // the plan step asked its planner(s): out with the question, back with the answer
      planHops(body).forEach(([, p, answer]) => {
        if (nodes.some(n => n.id === 'plan:' + p)) { dot(['step:plan', 'plan:' + p], '#b48cff', 'which agent?'); dot(['plan:' + p, 'step:plan'], '#b48cff', answer); }
        else say('orchestrator', answer, '#d6c2ff');
      });
      return;
    }
    const step = stepFor(e.kind, body);
    if (step) { highlight(step.id, step.on); return; }
    const edge = edgeFor(e.kind, body);
    // Remember who consumes each published message: request.new is read by the orchestrator, work.<id> by that agent.
    if (e.kind === 'publish' && edge) msgEdge[e.ref_id] = [body.topic === 'request.new' ? 'orchestrator' : edge[1], edge[0]];
    // A dead letter is rejected by its consumer and parked on the bus, so the red dot goes consumer -> bus.
    if (e.kind === 'dead' && msgEdge[e.ref_id]) dot([msgEdge[e.ref_id][0], 'bus'], '#d00', 'dead: ' + (body.error || 'letter'));
    else if (edge) {
      const topic = body.topic || '', mid = (body.payload || {}).message_id;
      if (topic.startsWith('work.')) workedBy[mid] = topic.slice(5);
      let route = routeOf(pathFor(e.kind, body));
      if (topic.startsWith('result.') && workedBy[mid]) route = [workedBy[mid]].concat(route);  // agent replied to delivery
      const st = (body.payload || {}).status;  // green answer, amber declined (rejected), blue question (input_required)
      const color = !topic.startsWith('result.') ? null : st === 'rejected' ? '#e0b252' : st === 'input_required' ? '#7fb2ff' : st === 'done' ? '#4fd18b' : '#d00';
      dot(route, color, labelFor(e.kind, body));
    }
    if (e.kind === 'publish' && (body.topic === 'agent.up' || body.topic === 'agent.down' || body.topic === 'factory.create')) {
      later();
      if (body.topic === 'agent.up' && body.payload && body.payload.agent_id) setTimeout(() => pulse(body.payload.agent_id), 400);  // respawn / spawn pulse
    }
  }
  // Sub-graph under a node (the orchestrator's steps, with its planners under `plan`); highlight the active step.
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
    const steps = STEP_NODES.map(id => ({ id: 'step:' + id, label: id }));
    const plans = planners.map(id => ({ id: 'plan:' + id, label: id, type: 'planner' }));
    addSubGraph('orchestrator', steps.concat(plans),
      STEP_LINKS.map(([a, b]) => ({ source: 'step:' + a, target: 'step:' + b })).concat(planners.map(id => ({ source: 'step:plan', target: 'plan:' + id }))));
  }
  function highlight(id, on) { const n = nodes.find(x => x.id === id); if (n) { n.active = on !== false; render(); } }
  root.graph = { refresh, onEvent, addSubGraph, highlight };
  refresh();
})(typeof window !== 'undefined' ? window : globalThis);
