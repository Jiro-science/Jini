import { useState } from 'react'

import DecideExpense from '../components/DecideExpense'
import Icon, { type IconName } from '../components/Icon'
import { requestPath } from '../expenseRequests'
import { formatDay } from '../format'
import type { Todo as TodoData, TodoTask } from '../api'

// « À faire pour moi » (#22, SPEC §4.8) : tâches calculées par le serveur à partir des circuits.
// Les tâches de même nature tiennent sur une ligne, avec leur nombre et l'échéance la plus proche.
type Tone = 'attente' | 'ko' | 'info'

const LABELS: Record<
  string,
  { one: string; many: (count: number) => string; action: string; icon: IconName; tone: Tone }
> = {
  capital_validate: {
    one: 'Un mouvement de capital attend votre validation',
    many: (n) => `${n} mouvements de capital attendent votre validation`,
    action: 'Examiner',
    icon: 'capital',
    tone: 'attente',
  },
  capital_oppose_possible: {
    one: 'Un mouvement de capital validé est ouvert à votre opposition',
    many: (n) => `${n} mouvements de capital validés sont ouverts à votre opposition`,
    action: 'Examiner',
    icon: 'capital',
    tone: 'info',
  },
  capital_verify: {
    one: 'Une ligne du capital attend votre vérification',
    many: (n) => `${n} lignes du capital attendent votre vérification`,
    action: 'Vérifier',
    icon: 'check',
    tone: 'info',
  },
  capital_payment: {
    one: 'Il vous reste une partie de vos actions à libérer',
    many: () => 'Il vous reste une partie de vos actions à libérer',
    action: 'Voir',
    icon: 'capital',
    tone: 'info',
  },
  signature: {
    one: 'Un document attend votre signature',
    many: (n) => `${n} documents attendent votre signature`,
    action: 'Signer',
    icon: 'signatures',
    tone: 'attente',
  },
  report_handle: {
    one: 'Un signalement sur le capital vous est confié',
    many: (n) => `${n} signalements sur le capital vous sont confiés`,
    action: 'Traiter',
    icon: 'alert',
    tone: 'ko',
  },
  bootstrap_review: {
    one: "L'initialisation de Jini attend votre réponse",
    many: () => "L'initialisation de Jini attend votre réponse",
    action: 'Examiner',
    icon: 'check',
    tone: 'attente',
  },
  second_passkey: {
    one: 'Faites relever votre passkey pour ouvrir vos accès',
    many: () => 'Faites relever votre passkey pour ouvrir vos accès',
    action: 'Enregistrer',
    icon: 'account',
    tone: 'attente',
  },
  expense_validate: {
    one: 'Une dépense attend votre validation',
    many: (n) => `${n} dépenses attendent votre validation`,
    action: 'Examiner',
    icon: 'clock',
    tone: 'attente',
  },
  expense_request_validate: {
    one: 'Une demande de dépense attend votre validation',
    many: (n) => `${n} demandes de dépense attendent votre validation`,
    action: 'Examiner',
    icon: 'clock',
    tone: 'attente',
  },
  expense_advance_pay: {
    one: 'Une avance de frais est à verser',
    many: (n) => `${n} avances de frais sont à verser`,
    action: 'Verser',
    icon: 'expenses',
    tone: 'attente',
  },
  expense_request_pay: {
    one: 'Une demande accordée est à payer',
    many: (n) => `${n} demandes accordées sont à payer`,
    action: 'Payer',
    icon: 'expenses',
    tone: 'info',
  },
  expense_advance_justify: {
    one: 'Votre avance de frais est à justifier',
    many: (n) => `${n} avances de frais sont à justifier`,
    action: 'Justifier',
    icon: 'clip',
    tone: 'attente',
  },
  expense_advance_return: {
    one: "Le reste d'une avance est à récupérer",
    many: (n) => `${n} restes d'avance sont à récupérer`,
    action: 'Voir',
    icon: 'expenses',
    tone: 'info',
  },
  expense_advance_complete: {
    one: "Une avance n'a pas suffi : elle est à compléter",
    many: (n) => `${n} avances sont à compléter`,
    action: 'Compléter',
    icon: 'expenses',
    tone: 'info',
  },
  expense_request_close: {
    one: 'Une demande de dépense est prête à clôturer',
    many: (n) => `${n} demandes de dépense sont prêtes à clôturer`,
    action: 'Clôturer',
    icon: 'check',
    tone: 'info',
  },
  expense_request_expiring: {
    one: 'Votre demande de dépense expire bientôt',
    many: (n) => `${n} demandes de dépense expirent bientôt`,
    action: 'Voir',
    icon: 'clock',
    tone: 'ko',
  },
  payee_verify: {
    one: "Un bénéficiaire est à vérifier avant d'être payé",
    many: (n) => `${n} bénéficiaires sont à vérifier avant d'être payés`,
    action: 'Vérifier',
    icon: 'check',
    tone: 'attente',
  },
  expense_pay: {
    one: 'Une dépense approuvée attend son paiement',
    many: (n) => `${n} dépenses approuvées attendent leur paiement`,
    action: 'Payer',
    icon: 'expenses',
    tone: 'info',
  },
  expense_correction: {
    one: "La correction d'une dépense payée attend votre décision",
    many: (n) => `${n} corrections de dépenses payées attendent votre décision`,
    action: 'Décider',
    icon: 'expenses',
    tone: 'attente',
  },
  commitment_renewal: {
    one: 'Un engagement arrive à renouvellement : toujours utile ?',
    many: (n) => `${n} engagements arrivent à renouvellement : toujours utiles ?`,
    action: 'Répondre',
    icon: 'clock',
    tone: 'info',
  },
  commitment_expense_outdated: {
    one: "Un engagement a des dépenses à l'ancien montant",
    many: (n) => `${n} engagements ont des dépenses à l'ancien montant`,
    action: 'Voir',
    icon: 'alert',
    tone: 'attente',
  },
  report_escalated: {
    one: 'Un signalement sans réponse est à trancher au registre des décisions',
    many: (n) => `${n} signalements sans réponse sont à trancher au registre des décisions`,
    action: 'Trancher',
    icon: 'alert',
    tone: 'ko',
  },
  vault_reading: {
    one: 'Un document vous attend pour lecture',
    many: (n) => `${n} documents vous attendent pour lecture`,
    action: 'Lire',
    icon: 'documents',
    tone: 'info',
  },
  expense_receipt_missing: {
    one: "Le justificatif d'une de vos dépenses manque",
    many: (n) => `Les justificatifs de ${n} de vos dépenses manquent`,
    action: 'Ajouter',
    icon: 'clip',
    tone: 'ko',
  },
}

const DATE = new Intl.DateTimeFormat('fr-FR', {
  day: 'numeric',
  month: 'long',
  hour: '2-digit',
  minute: '2-digit',
})
// Échéances fixées au jour : l'heure n'apprendrait rien.
const BY_DAY = new Set([
  'capital_payment',
  'signature',
  'vault_reading',
  'expense_advance_pay',
  'expense_request_pay',
  'expense_request_expiring',
])
const AT_ONCE = 4

type Decided = { task: TodoTask; outcome: string; at: number }
const SOON_MS = 3 * 24 * 3600 * 1000

type TaskGroup = {
  kind: string
  path: string
  id: string | null
  count: number
  due_at: string | null
}

/** Où mène une ligne : la fiche s'il n'y en a qu'une, sinon la bonne liste. */
function target({ kind, path, id, count }: TaskGroup): string {
  if (kind === 'expense_validate') return `${path}#decide`
  if (/^expense_(request|advance)_/.test(kind))
    return requestPath(count === 1 && id ? id : undefined)
  return kind === 'payee_verify' ? requestPath() : path
}

function groupTasks(tasks: TodoTask[]): TaskGroup[] {
  const groups = new Map<string, TaskGroup>()
  for (const task of tasks) {
    const key = `${task.kind} ${task.path}`
    const group = groups.get(key)
    if (!group) {
      const { kind, path, resource_id: id, due_at } = task
      groups.set(key, { kind, path, id, count: 1, due_at })
      continue
    }
    group.count += 1
    if (task.due_at && (!group.due_at || new Date(task.due_at) < new Date(group.due_at)))
      group.due_at = task.due_at
  }
  return [...groups.values()]
}

export default function TodoList({ todo }: { todo: TodoData }) {
  const [now] = useState(() => Date.now())
  const [decided, setDecided] = useState<Decided[]>([])
  if (todo.tasks.length === 0 && decided.length === 0)
    return (
      <p className="subtitle" data-testid="todo-empty">
        Les validations, échéances et justificatifs à fournir apparaîtront ici.
      </p>
    )
  // Les premières dépenses se décident ici ; au-delà, leur liste permet d'en valider plusieurs.
  const direct = todo.tasks
    .filter((t) => t.expense && !decided.some((d) => d.task.resource_id === t.resource_id))
    .slice(0, AT_ONCE - decided.length)
  // Une dépense décidée garde sa ligne : sinon la suivante prendrait sa place sous le doigt, et un
  // second toucher la validerait sans l'avoir lue.
  const lines: { task: TodoTask; outcome?: string }[] = direct.map((task) => ({ task }))
  for (const d of decided.toSorted((one, two) => one.at - two.at)) lines.splice(d.at, 0, d)
  const known = new Set(lines.map((line) => line.task.resource_id))
  return (
    <ul className="rows tasks" aria-label="À faire pour moi" data-testid="todo">
      {lines.map(({ task, outcome }, at) => (
        <DecideExpense
          key={task.resource_id}
          task={task}
          outcome={outcome}
          onDecided={(result) => setDecided((all) => [...all, { task, outcome: result, at }])}
        />
      ))}
      {groupTasks(todo.tasks.filter((t) => !known.has(t.resource_id) || !t.expense)).map(
        (group) => {
          const label = LABELS[group.kind]
          const soon = group.due_at && new Date(group.due_at).getTime() - now < SOON_MS
          return (
            <li
              key={`${group.kind}-${group.path}`}
              data-testid="todo-task"
              data-kind={group.kind}
              data-count={group.count}
            >
              <a href={target(group)}>
                <span className={`tile ${label?.tone ?? 'info'}`}>
                  <Icon name={label?.icon ?? 'check'} />
                </span>
                <span className="row-title">
                  {!label ? group.kind : group.count === 1 ? label.one : label.many(group.count)}
                </span>
                {group.due_at && (
                  <span className={soon ? 'due soon' : 'due'}>
                    avant le{' '}
                    {BY_DAY.has(group.kind)
                      ? formatDay(group.due_at)
                      : DATE.format(new Date(group.due_at))}
                  </span>
                )}
                <span className="row-action">{label?.action ?? 'Ouvrir'}</span>
              </a>
            </li>
          )
        },
      )}
    </ul>
  )
}
