/* outside pywebview (dev_server.py, ?dev): the same API over HTTP */
if (location.search.includes('dev')) {
  window.pywebview = {api: new Proxy({}, {get: (_, name) => (...args) =>
    fetch('/api/' + name, {method: 'POST', body: JSON.stringify(args)}).then(r => r.json())})};
  addEventListener('load', () => dispatchEvent(new Event('pywebviewready')));
}
