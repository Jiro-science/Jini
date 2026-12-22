import { SETTING_GROUPS } from './labels'
import { visibleEntries } from './menu'

// Recherche du menu et des Réglages : des pages et des réglages, jamais des données. Tout est déjà
// dans l'interface, rien n'est envoyé au serveur.

export type Found = { href: string; label: string; context: string }

// Mots qu'on tape en cherchant une page, en plus de son nom.
const WORDS: Record<string, string> = {
  '/messagerie': 'message discussion écrire conversation groupe canal équipe chat notification',
  '/capital': 'actions associés parts répartition pourcentage phases apports',
  '/capital/registre': 'mouvements registre céder cession valider opposition versement',
  '/fiche': 'mes actions ma part',
  '/programmes': 'investissement levée de fonds',
  '/prets': 'emprunt dette remboursement intérêts',
  '/dividendes': 'bénéfices distribution',
  '/statuts': 'règles majorité pacte',
  '/expenses': 'achat facture note de frais justificatif payer valider',
  '/revenues': 'entrées argent ventes',
  '/budgets': 'plafond pôle',
  '/engagements': 'loyer abonnement contrat échéance',
  '/rapport-mensuel': 'bilan mois graphique',
  '/files': 'justificatif pièce photo',
  '/decisions': 'vote nomination droits assemblée procès-verbal',
  '/objectifs': 'projet but avancement',
  '/signatures': 'signer contrat document',
  '/coffre-fort': 'contrat attestation papier officiel',
  '/modeles': 'contrat attestation reçu ordre de mission word créer document',
  '/paie': 'salaire bulletin prime congé absence comptable contrat',
  '/fiches-de-paie': 'salaire bulletin',
  '/patrimoine': 'bien matériel ordinateur véhicule',
  '/partenaires': 'partenariat fournisseur client contrat convention',
  '/reinitialisations': 'passkey perdue téléphone volé débloquer compte facteur connexion',
  '/directory': 'organigramme personne collègue équipe inviter inscrire employé départ',
  '/departments': 'équipe service',
  '/reglages': 'paramètres configuration seuil délai',
  '/guide': 'aide comment',
  '/account': 'photo passkey déconnexion remboursement',
}

/** Sans accents ni majuscules : « reglages » trouve « Réglages ». */
export function plain(text: string): string {
  return text.normalize('NFD').replace(/\p{M}/gu, '').replace(/’/g, "'").toLowerCase()
}

/** Chaque mot tapé doit se trouver dans le texte. */
export function matches(query: string, text: string): boolean {
  const where = plain(text)
  return plain(query)
    .split(/\s+/)
    .every((word) => where.includes(word))
}

export function findSettings(query: string): Found[] {
  return SETTING_GROUPS.flatMap((group) =>
    Object.entries(group.settings)
      .filter(([, [label, help]]) => matches(query, `${label} ${help} ${group.title}`))
      .map(([key, [label]]) => ({
        href: `/reglages#${group.id}/${key}`,
        label,
        context: 'Réglage',
      })),
  )
}

/** Pages permises à la personne, puis réglages si elle les voit. */
export function find(query: string, reader: Parameters<typeof visibleEntries>[0]): Found[] {
  if (!query.trim()) return []
  const entries = visibleEntries(reader)
  const pages = entries
    .filter((e, i) => entries.findIndex((other) => other.path === e.path) === i)
    .filter((e) => matches(query, `${e.label} ${WORDS[e.path] ?? ''}`))
    .map((e) => ({ href: e.path, label: e.label, context: 'Page' }))
  const settings = reader.permissions.includes('settings.read') ? findSettings(query) : []
  return [...pages, ...settings].slice(0, 12)
}
