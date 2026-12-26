import { ApiError, uploadFile } from './api'

/** Envoie des fichiers ; rend leurs identifiants, dans l'ordre. */
export const uploadAll = (files: readonly File[]): Promise<string[]> =>
  Promise.all(files.map(async (file) => (await uploadFile(file)).id))

/** Pourquoi un fichier n'est pas parti, dit simplement. */
export function uploadFailure(error: unknown): string {
  const code = error instanceof ApiError ? error.code : null
  if (code === 'file_too_large') return 'Fichier trop lourd : 20 Mo au plus.'
  if (error instanceof ApiError && [415, 422].includes(error.status))
    return 'Fichier refusé : PDF, photo, Word ou Excel seulement.'
  return "Le fichier n'est pas parti, et rien n'a été enregistré. Vérifiez votre connexion, puis réessayez."
}
