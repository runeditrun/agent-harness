// The locked pass supplies a fresh, installation-bound Uptime read and an
// idempotent native mutation. Only the aggregate leaves the private pass.
export async function runLamp({ admission, item, callTool, mutate, uptime }) {
 const observation = await uptime();
 const mapping = admission.componentByMonitor;
 if (!observation || !item.cursor || observation.key !== item.cursor || observation.at !== item.at ||
     !mapping || !Object.hasOwn(mapping, observation.subject)) return;
 const id = mapping[observation.subject];
 if (typeof id !== 'string' || !id.length) return;

 const { components } = await callTool('lamp.components.list', {});
 const matches = components.filter(component => component.id === id);
 if (matches.length !== 1 || typeof matches[0].name !== 'string' || !matches[0].name.trim()) return;
 const operation = 'lamp.incidents.draft';
 const name = matches[0].name.trim();
 const args = item.intent ? item.intent.args : {
  title: `Failing availability check for ${name}`,
  body: `The availability check for ${name} recorded a failure at ${observation.at}. The incident is still open in Uptime.`,
  component_ids: [id],
 };
 if (item.intent && (item.intent.name !== operation || !args || Object.keys(args).length !== 3 ||
     !Array.isArray(args.component_ids) || args.component_ids.length !== 1 || args.component_ids[0] !== id ||
     typeof args.title !== 'string' || typeof args.body !== 'string')) return;
 const draft = await mutate(operation, args);
 if (!draft?.id || !draft.revision) return;
 const read = await callTool('lamp.incidents.read', { id: draft.id });
 if (read.id === draft.id && read.revision === draft.revision && read.title === args.title && read.body === args.body) {
  return { persisted_draft_delta: 1 };
 }
}
