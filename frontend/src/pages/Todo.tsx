import type { Todo as TodoData } from '../api'

// « À faire pour moi » (#22, SPEC §4.8) : tâches calculées par le serveur à partir des circuits.
const LABELS: Record<string, string> = {
  capital_validate: 'Un mouvement de capital attend votre validation',
  capital_oppose_possible: 'Un mouvement de capital validé est ouvert à votre opposition',
  capital_verify: 'Une ligne du capital attend votre vérification',
  report_handle: 'Un signalement sur le capital vous est confié',
  bootstrap_review: "L'initialisation de Jini attend votre réponse",
  second_passkey: 'Enregistrez une seconde passkey pour ouvrir vos accès',
  expense_validate: 'Une dépense attend votre validation',
  expense_pay: 'Une dépense approuvée attend son paiement',
  commitment_renewal: 'Un engagement arrive à renouvellement : toujours utile ?',
  report_escalated: 'Un signalement sans réponse est à trancher au registre des décisions',
  expense_receipt_missing: "Le justificatif d'une de vos dépenses manque",
}

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })
const NUMBER = new Intl.NumberFormat('fr-FR')

export default function TodoList({ todo }: { todo: TodoData }) {
  const { my_shares, total_shares } = todo.dashboard
  return (
    <>
      <h2>À faire pour moi</h2>
      {todo.tasks.length === 0 ? (
        <p data-testid="todo-empty">Rien à faire pour l'instant.</p>
      ) : (
        <ul className="list" data-testid="todo">
          {todo.tasks.map((task, index) => (
            <li
              key={`${task.kind}-${task.resource_id ?? index}`}
              data-testid="todo-task"
              data-kind={task.kind}
            >
              <a href={task.path}>{LABELS[task.kind] ?? task.kind}</a>
              {task.due_at && <small> — jusqu'au {DATE.format(new Date(task.due_at))}</small>}
            </li>
          ))}
        </ul>
      )}
      {total_shares > 0 && (
        <p data-testid="dashboard-shares">
          Capital : {NUMBER.format(total_shares)} actions effectives
          {my_shares > 0 &&
            `, dont ${NUMBER.format(my_shares)} à vous (${((my_shares * 100) / total_shares).toFixed(2).replace('.', ',')} %)`}
          .
        </p>
      )}
    </>
  )
}
