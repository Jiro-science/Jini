/** Mots cherchés sans accents ni majuscules : « clarisse » trouve « Clarisse ». */
export function matches(text: string, search: string): boolean {
  const plain = (value: string) =>
    value
      .normalize('NFD')
      .replace(/\p{Diacritic}/gu, '')
      .toLowerCase()
  return plain(search)
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => plain(text).includes(word))
}
