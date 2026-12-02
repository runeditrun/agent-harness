// A disclosure rendered 2 s after load (a summary press waits for it, as a role press waits for its control), and text
// that arrives 1.5 s after a press (a line's texts are waited for after its presses).
addEventListener('DOMContentLoaded', () => {
  setTimeout(() => {
    const d = document.createElement('details'), s = document.createElement('summary'), p = document.createElement('p');
    s.textContent = 'Members of platform'; p.textContent = 'Late member A'; d.append(s, p); document.body.append(d);
  }, 2000);
  document.getElementById('load').addEventListener('click', () => setTimeout(() => { document.getElementById('out').textContent = 'Contact panel loaded'; }, 1500));
  setTimeout(() => {
    const placeholder = document.getElementById('hours');
    const button = placeholder.cloneNode(true);
    button.disabled = false;
    button.addEventListener('click', () => { document.getElementById('out').textContent = 'Office hours loaded'; });
    placeholder.replaceWith(button);
  }, 1500);
});
