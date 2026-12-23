import type { Overview } from './api'

export type Mode = 'people' | 'channel' | 'team'
/** Par où commencer : « Créer une équipe », ou « Nouveau canal » d'une équipe. */
export type Start = { mode: Mode; team?: string }

/** Ce que la personne peut créer. */
export const creatable = (overview: Overview): Mode[] => [
  'people',
  ...(overview.teams.some((t) => t.can_add_channel) ? ['channel' as const] : []),
  ...(overview.can_create_team ? ['team' as const] : []),
]
