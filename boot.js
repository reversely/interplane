// Static copy: the service worker answers /api from recorded files. Until it controls the page, wait and reload.
(() => {
  const base = window.STATIC_BASE
  if (!('serviceWorker' in navigator)) { document.write('<p style="font:16px system-ui;padding:24px">This demo needs a browser with service workers.</p>'); return }
  if (navigator.serviceWorker.controller) return
  document.documentElement.style.visibility = 'hidden'
  navigator.serviceWorker.register(base + 'sw.js', {scope: base})
    .then(() => navigator.serviceWorker.ready)
    .then(() => location.reload())
})()
