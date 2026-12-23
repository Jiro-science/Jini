// Notifications de la messagerie (Web Push). Ce programme ne garde rien et n'intercepte aucune
// requête : il affiche la notification et ouvre la conversation.

self.addEventListener('push', (event) => {
  let content
  try {
    content = event.data.json()
  } catch {
    content = {}
  }
  const path = safePath(content.path)
  event.waitUntil(
    self.registration.showNotification(String(content.title ?? 'Jini'), {
      body: String(content.body ?? 'Nouveau message'),
      tag: String(content.tag ?? 'jini'),
      renotify: true,
      icon: '/taxipay-favicon-192.png',
      data: { path },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const path = safePath(event.notification.data?.path)
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (windows) => {
      // Une page Messagerie déjà ouverte ; jamais une autre, où une saisie serait perdue.
      const showing = (path) => windows.find((w) => new URL(w.url).pathname === path)
      const open = showing('/messagerie/fenetre') ?? showing('/messagerie')
      if (!open) return self.clients.openWindow(path)
      open.postMessage({ open: path.split('#')[1] ?? '' })
      return open.focus()
    }),
  )
})

// Seulement une conversation de Jini, ou un de ses fils, jamais une adresse venue d'ailleurs.
function safePath(path) {
  return /^\/messagerie#[0-9a-f-]{36}(:[0-9a-f-]{36})?$/.test(path) ? path : '/messagerie'
}
