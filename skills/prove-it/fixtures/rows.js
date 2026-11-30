// Rows whose own controls share one name (each key's "Details: Project key"), as a key list has them: only the
// press after a row's name opens that row's panel.
const $ = id => document.getElementById(id); let key = '';
for (const b of document.querySelectorAll('button[data-key]')) b.addEventListener('click', () => { key = b.dataset.key; $('title').textContent = `Project key: ${key}`; $('panel').showModal(); });
$('revoke').addEventListener('click', () => { $('panel').close(); $('status').textContent = `Revoked ${key}`; });
$('close').addEventListener('click', () => $('panel').close());
