import type { Overview } from './api'

export type Mode = 'people' | 'channel' | 'team'
/** Par où commencer ; un canal nomme toujours son équipe. */
export type Start = { mode: 'people' | 'team' } | { mode: 'channel'; team: string }

/** Ce que la personne peut créer depuis « Nouveau ». Un canal se crée dans son équipe seulement. */
export const creatable = (overview: Overview): Exclude<Mode, 'channel'>[] => [
  'people',
  ...(overview.can_create_team ? ['team' as const] : []),
]
