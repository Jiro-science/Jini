import type { ExpenseItem } from '../api'
import { expenseState } from '../expenseState'

export default function ExpenseStatus({ expense: e }: { expense: ExpenseItem }) {
  const { label, tone } = expenseState(e)
  const className = `pill ${tone}`.trim()
  return e.payment_status ? (
    <span className={className} data-testid="expense-payment" data-payment={e.payment_status}>
      {label}
    </span>
  ) : (
    <span className={className} data-testid="expense-status">
      {label}
    </span>
  )
}
