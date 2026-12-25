// A session for customers' messages alone. It starts with its own short page and one shell (roles/customer-messages.md) in place of
// everything a manager is told, because that costs many times what the answer does.

const reads = 'happytohelp.outside_desk.read', forms = ['happytohelp.outside_desk.earlier', 'happytohelp.outside_desk.draft'];

// Only messages in a desk the owner keeps, and nothing else that woke the session. A person who asked to stop is not a message.
export const onlyMessages = people => people.length > 0
 && people.every(row => row.tool === 'happytohelp' && row.kind === 'wrote' && !row.note && !row.held && row.open?.tool === reads);

// What door-call.py batch reads: every waiting message, then how an earlier answer is found and a draft left.
export const messageCalls = people => [...new Set(people.map(({ open }) => JSON.stringify({ name: open.tool, arguments: open.args }))),
 JSON.stringify({ forms })].join('\n');
