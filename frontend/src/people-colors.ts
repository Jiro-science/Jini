/** Couleur d'une personne : son rang d'enregistrement la fixe, quel que soit l'ordre d'affichage.
 * Huit teintes distinctes ; au-delà, un gris. Le nom est toujours écrit à côté. */
export function personColor(rank: number): string {
  return rank < 8 ? `person-${rank}` : 'person-other'
}
