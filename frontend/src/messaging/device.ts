import { addDevice, removeDevice, silenceDevices } from './api'

// Notifications sur cet appareil (Web Push). Le contenu voyage chiffré jusqu'à l'appareil.

const WORKER = '/sw.js'

/** « install » : iPhone, où les notifications exigent Jini sur l'écran d'accueil. */
export type DeviceState = 'unavailable' | 'install' | 'blocked' | 'off' | 'on'

function supported(): boolean {
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
}

async function current(): Promise<PushSubscription | null> {
  if (!supported()) return null
  const worker = await navigator.serviceWorker.getRegistration('/')
  return (await worker?.pushManager.getSubscription()) ?? null
}

export async function deviceState(): Promise<DeviceState> {
  if (!supported()) return /iPhone|iPad/.test(navigator.userAgent) ? 'install' : 'unavailable'
  if (Notification.permission === 'denied') return 'blocked'
  return (await current()) ? 'on' : 'off'
}

async function register(subscription: PushSubscription, resume = false) {
  const { endpoint, keys } = subscription.toJSON()
  if (!endpoint || !keys?.p256dh || !keys.auth) throw new Error('Appareil non pris en charge')
  return addDevice({ endpoint, public_key: keys.p256dh, auth_secret: keys.auth, resume })
}

export async function enableDevice(key: string): Promise<DeviceState> {
  if ((await Notification.requestPermission()) !== 'granted') return deviceState()
  await navigator.serviceWorker.register(WORKER)
  const worker = await navigator.serviceWorker.ready
  // Un abonnement fait avec une ancienne clé du serveur ne servirait plus.
  await (await worker.pushManager.getSubscription())?.unsubscribe()
  await register(
    await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }),
  )
  return 'on'
}

export async function disableDevice(): Promise<void> {
  const subscription = await current()
  if (!subscription) return
  await removeDevice(subscription.endpoint)
  await subscription.unsubscribe()
}

/** Partout, y compris sur un téléphone perdu. */
export async function silenceEverywhere(): Promise<void> {
  await silenceDevices()
  await (await current())?.unsubscribe()
}

const OWNER = 'jini.device-owner'

/** À chaque connexion : les notifications suivent la personne connectée, plus la précédente, et
 * s'arrêtent avec cette session. Un appareil coupé partout ne se réactive pas ainsi. */
export async function claimDevice(userId: string, connectedAt: string): Promise<void> {
  const owner = `${userId} ${connectedAt}`
  if (sessionStorage.getItem(OWNER) === owner) return
  const subscription = await current()
  if (subscription && !(await register(subscription, true)).active) await subscription.unsubscribe()
  sessionStorage.setItem(OWNER, owner)
}
