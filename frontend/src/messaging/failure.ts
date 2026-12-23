import { ApiError } from '../api'

/** Ce qu'on affiche quand une action ne passe pas : la raison du serveur s'il en donne une. */
export const failureOf = (error: unknown): string =>
  error instanceof ApiError && error.reason
    ? error.reason
    : "Ce n'est pas passé. Réessayez dans un instant."
