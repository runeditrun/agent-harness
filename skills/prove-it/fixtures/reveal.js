// A key shown once beside its own Copy, which writes it to the clipboard and, as some apps do, repeats it in a status line;
// the test form's field takes it by paste. The key is made up: test-form.mjs must never print it (try.mjs checks).
const key = 'synthetic-walk-key-0001', $ = id => document.getElementById(id);
$('show').addEventListener('click', () => { $('key').textContent = key; $('copy').hidden = false; $('done').hidden = false; });
$('copy').addEventListener('click', async () => { await navigator.clipboard.writeText(key); $('result').textContent = `Copied ${key}`; });
$('done').addEventListener('click', () => { $('key').textContent = 'hidden'; $('copy').hidden = true; $('done').hidden = true; $('result').textContent = ''; });
$('test').addEventListener('submit', e => { e.preventDefault();
  $('result').textContent = $('pk').value === key && $('title').value && $('sev').value === 'critical' ? 'Test event accepted' : 'Test event refused'; });
