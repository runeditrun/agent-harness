// The checker's TEST page, served on a second origin (try.mjs: localhost, where the tool's pages are on 127.0.0.1): it
// takes the address the tool's own Copy put on the clipboard by paste, and accepts it only here, on that origin.
// The key is reveal.js's, made up: test-form.mjs must never print it (try.mjs checks).
const $ = id => document.getElementById(id);
$('send').addEventListener('click', () => { $('status').textContent = $('dsn').value === 'synthetic-walk-key-0001' && location.hostname === 'localhost' ? 'Test error accepted' : 'Test error refused'; });
$('clear').addEventListener('click', () => { $('dsn').value = ''; $('status').textContent = ''; });
