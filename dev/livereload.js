// Live reload for the development server (dev/server.py). Production pages never load it.
(() => {
  let boot = '';
  const source = new EventSource('/__dev/events');

  source.addEventListener('boot', e => {
    if (boot && boot !== e.data) location.reload();   // the server was restarted
    boot = e.data;
  });

  source.addEventListener('change', e => {
    const files = JSON.parse(e.data);
    const links = [...document.querySelectorAll('link[rel="stylesheet"]')];
    const sheets = files.map(f => links.find(l => new URL(l.href).pathname === '/' + f));
    if (!files.every((f, i) => f.endsWith('.css') && sheets[i])) return location.reload();
    for (const old of sheets) {
      const next = old.cloneNode();
      next.href = new URL(old.href).pathname + '?t=' + Date.now();
      next.addEventListener('load', () => old.remove());   // the old one stays until the new one is ready: no flash
      next.addEventListener('error', () => next.remove());
      old.after(next);
    }
  });
})();
