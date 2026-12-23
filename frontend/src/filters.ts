// Filtres en pastilles : chaque choix dit combien de lignes il montre.

export type Choice<K extends string = string> = { key: K; label: string; count?: number }

/** Compte les lignes par clé, dans l'ordre donné, « Tous » d'abord. */
export function counted<T, const K extends string>(
  rows: readonly T[],
  all: string,
  kinds: readonly { key: K; label: string; keeps: (row: T) => boolean }[],
): Choice<K | 'all'>[] {
  return [
    { key: 'all', label: all, count: rows.length },
    ...kinds.map(({ key, label, keeps }) => ({ key, label, count: rows.filter(keeps).length })),
  ]
}

/** Un choix par valeur présente (catégorie, pôle…), dans l'ordre alphabétique. */
export function byValue<T>(
  rows: readonly T[],
  read: (row: T) => string | null | undefined,
  label: (value: string) => string = (value) => value,
): { key: string; label: string; keeps: (row: T) => boolean }[] {
  const values = new Set(rows.map(read).filter((v): v is string => !!v))
  return [...values]
    .map((value) => ({ key: value, label: label(value), keeps: (row: T) => read(row) === value }))
    .toSorted((a, b) => a.label.localeCompare(b.label, 'fr'))
}
