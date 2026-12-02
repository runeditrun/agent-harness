setTimeout(() => {
  history.pushState(null, '', '/setup');
  document.querySelector('input').disabled = false;
  document.querySelector('button').disabled = false;
}, 1500);
