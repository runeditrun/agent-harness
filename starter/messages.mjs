// A session for customers' messages alone. It starts with its own short page and one shell (roles/customer-messages.md) in place of
// everything a manager is told, because that costs many times what the answer does.

// Where a customer can wait: HappyToHelp's own inbox, or a desk the owner keeps. Each by the read that shows the message, with what
// door-call.py batch reads beside it. The page has the few fields an answer in the own inbox takes: its forms are two thousand tokens.
const desks = {
 'happytohelp.conversations.read': { name: 'happytohelp.articles.list', arguments: {} },
 'happytohelp.outside_desk.read': { forms: ['happytohelp.outside_desk.earlier', 'happytohelp.outside_desk.draft'] },
};

// Nothing but customers' messages woke the session. A person who asked to stop is not a message, and neither is held mail.
export const onlyMessages = people => people.length > 0
 && people.every(row => row.tool === 'happytohelp' && row.kind === 'wrote' && !row.note && !row.held && Object.hasOwn(desks, row.open?.tool));

// Every waiting message, then the help articles by title, or how an earlier answer is found in the kept desk and a draft left.
export const messageCalls = people => [...new Set([...people.map(({ open }) => JSON.stringify({ name: open.tool, arguments: open.args })),
 ...people.map(({ open }) => JSON.stringify(desks[open.tool]))])].join('\n');
