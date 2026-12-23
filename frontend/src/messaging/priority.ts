import type { Priority } from './api'

export const PRIORITY_LABELS = { important: 'Important', urgent: 'Urgent' }

export const PRIORITIES: Record<Priority, { label: string; help: string }> = {
  normal: { label: 'Normal', help: 'Le message habituel.' },
  important: { label: 'Important', help: "Marqué en orange pour qu'on le remarque." },
  urgent: { label: 'Urgent', help: 'Marqué en rouge, à lire tout de suite.' },
}
