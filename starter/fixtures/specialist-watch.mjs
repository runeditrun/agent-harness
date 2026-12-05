// Transport edge for the four paired seats. Only the legacy caller-authored
// draft/proposal doors are advertised. Neither is a count-only native job.
globalThis.fetch = async (url, init) => {
 const { origin, pathname, hostname } = new URL(url), seed = hostname.split('.')[0];
 if (pathname === '/.well-known/oauth-protected-resource/mcp') {
  return Response.json({ resource: origin + '/mcp', authorization_servers: ['https://business.example'] });
 }
 if (pathname !== '/mcp' || init.headers.Authorization !== 'Bearer fixture-watch') return new Response(null, { status: 403 });
 const { method, params } = JSON.parse(init.body);
 if (method === 'tools/list') {
  const name = seed === 'lamp' ? 'lamp.incidents.draft' : 'spool.proposals.create';
  return Response.json({ result: { tools: [{ name, inputSchema: { properties: { idempotency_key: {}, title: {} } },
   outputSchema: { properties: { id: {} } } }] } });
 }
 const at = Number(process.env.SYNTHETIC_EVENT_TIME);
 const result = {
  'uptime.monitors.list': { items: [{ id: 'synthetic-monitor', enabled: true, current: { state: 'Failing' } }] },
  'uptime.reports.read': { incidents: [{ id: 'synthetic-incident', startedAt: at, endedAt: null }] },
  'oncall.alerts.list': { data: { alerts: [{ id: 'synthetic-alert', observations: [
   { intent: 'trigger', acceptedAt: new Date(at).toISOString() },
  ] }] } },
 }[params.name];
 return Response.json({ result: { structuredContent: result } });
};
