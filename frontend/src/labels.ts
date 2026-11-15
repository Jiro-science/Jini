// Libellés affichés des fonctions et qualités (GLOSSARY.md). Une valeur inconnue s'affiche telle
// quelle plutôt que de disparaître.

const FUNCTION_LABELS: Record<string, string> = {
  president: 'Président',
  general_manager: 'Directeur général',
  finance: 'Finance',
  department_head: 'Responsable de pôle',
  employee: 'Employé',
  tech_admin: 'Administrateur technique',
  hr: 'Ressources humaines',
}

const CAPACITY_LABELS: Record<string, string> = {
  founder: 'Fondateur',
  external_shareholder: 'Associé extérieur',
}

export function functionLabel(fn: string): string {
  return FUNCTION_LABELS[fn] ?? fn
}

export function capacityLabel(capacity: string): string {
  return CAPACITY_LABELS[capacity] ?? capacity
}
