import type { ReactionCode } from './api'

export const REACTIONS: readonly { code: ReactionCode; sign: string; label: string }[] = [
  { code: 'like', sign: '👍', label: "D'accord" },
  { code: 'heart', sign: '❤️', label: "J'aime" },
  { code: 'laugh', sign: '😄', label: 'Drôle' },
  { code: 'surprise', sign: '😮', label: 'Surprise' },
  { code: 'sad', sign: '😢', label: 'Triste' },
  { code: 'thanks', sign: '🙏', label: 'Merci' },
  { code: 'done', sign: '✅', label: 'Fait' },
  { code: 'seen', sign: '👀', label: 'Je regarde' },
]
