setTimeout(() => {
  history.pushState(null, '', '/setup');
  document.querySelector('button').disabled = false;
}, 1500);
