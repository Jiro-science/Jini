import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  confirmBootstrap,
  contestBootstrap,
  fetchBootstrapReview,
  NotSignedInError,
  type BootstrapReview as Review,
  type ReviewedPerson,
} from '../api'
import { capacityLabel, functionLabel } from '../labels'

// Confirmation de l'initialisation (#16, ADR-0022). Le Président et les fondateurs du fichier
// vérifient que ce qui a été créé correspond au fichier qu'ils ont relu, puis confirment ou
// contestent. Le serveur décide seul qui voit cette page et qui peut répondre.

const DAY = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeZone: 'UTC' })
const INSTANT = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' })

// Les dates de début sont des jours (AAAA-MM-JJ), sans fuseau.
function formatDay(value: string): string {
  return DAY.format(new Date(`${value}T00:00:00Z`))
}

const STATUS_LABELS: Record<Review['status'], string> = {
  pending: 'En attente de confirmation : les droits ne sont pas encore ouverts.',
  confirmed: 'Confirmée : les droits issus de l’initialisation sont ouverts.',
  contested: 'Contestée : cette initialisation n’ouvrira jamais de droit.',
}

type Failure = 'reauthentication' | 'passkey' | 'refused' | 'other'

function failureOf(error: unknown): Failure {
  if (error instanceof ApiError) {
    if (error.code === 'reauthentication_required') return 'reauthentication'
    if (error.code === 'passkey_required') return 'passkey'
    if (error.code === 'bootstrap_review_refused') return 'refused'
  }
  return 'other'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; review: Review }
  | { type: 'none' }
  | { type: 'passkey' }
  | { type: 'signed-out' }
  | { type: 'error' }

export default function BootstrapReview() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<Failure | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    fetchBootstrapReview(controller.signal)
      .then((review) => setState({ type: 'ready', review }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
        else if (error instanceof ApiError && error.status === 404) setState({ type: 'none' })
        else if (failureOf(error) === 'passkey') setState({ type: 'passkey' })
        else setState({ type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function answer(action: () => Promise<Review>) {
    setBusy(true)
    setFailure(null)
    try {
      setState({ type: 'ready', review: await action() })
    } catch (error) {
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else setFailure(failureOf(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="page">
      <p>
        <a href="/account">← Mon compte</a>
      </p>
      <h1>Initialisation de Jini</h1>
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'none' && (
        <p data-testid="bootstrap-none">Aucune initialisation à examiner.</p>
      )}
      {(state.type === 'passkey' || failure === 'passkey') && (
        <SignInAgain testId="bootstrap-passkey">
          Cette page exige une connexion avec votre passkey.
        </SignInAgain>
      )}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure === 'reauthentication' && (
        <SignInAgain testId="bootstrap-reauthentication">
          Pour répondre, reconnectez-vous avec votre passkey : votre dernière authentification est
          trop ancienne.
        </SignInAgain>
      )}
      {failure === 'refused' && (
        <p role="alert" data-testid="bootstrap-error">
          Votre réponse n'a pas été enregistrée : l'initialisation a changé entre-temps. Rechargez
          la page.
        </p>
      )}
      {failure === 'other' && (
        <p role="alert" data-testid="bootstrap-error">
          Une erreur est survenue. Réessayez dans un instant.
        </p>
      )}
      {state.type === 'ready' && (
        <ReviewDetails
          review={state.review}
          busy={busy}
          onConfirm={() => answer(() => confirmBootstrap(state.review.run_id))}
          onContest={(reason) => answer(() => contestBootstrap(state.review.run_id, reason))}
        />
      )}
    </main>
  )
}

function SignInAgain({ testId, children }: { testId: string; children: string }) {
  return (
    <div className="notice" role="alert" data-testid={testId}>
      <p>{children}</p>
      <a className="button" href="/api/auth/login">
        Me reconnecter avec ma passkey
      </a>
    </div>
  )
}

function ReviewDetails({
  review,
  busy,
  onConfirm,
  onContest,
}: {
  review: Review
  busy: boolean
  onConfirm: () => Promise<void>
  onContest: (reason: string) => Promise<void>
}) {
  return (
    <>
      <p data-testid="bootstrap-status" data-status={review.status}>
        {STATUS_LABELS[review.status]}
      </p>
      <dl className="details">
        <dt>Exécutée le</dt>
        <dd>{INSTANT.format(new Date(review.executed_at))}</dd>
        <dt>Empreinte du fichier (SHA-256)</dt>
        <dd>
          <code className="fingerprint" data-testid="bootstrap-fingerprint">
            {review.file_sha256}
          </code>
        </dd>
      </dl>
      <p>
        Vérifiez que l'empreinte est celle du fichier que vous avez relu, et que chaque personne,
        fonction, qualité et date ci-dessous y figure telle quelle.
      </p>
      <ul className="people" data-testid="bootstrap-people">
        {review.people.map((person, index) => (
          <PersonRow key={index} person={person} />
        ))}
      </ul>
      {review.my_review && (
        <p data-testid="bootstrap-my-review" data-outcome={review.my_review}>
          {review.my_review === 'confirmed'
            ? 'Vous avez confirmé cette initialisation.'
            : 'Vous avez contesté cette initialisation.'}
        </p>
      )}
      {review.can_review && <Answer busy={busy} onConfirm={onConfirm} onContest={onContest} />}
    </>
  )
}

function PersonRow({ person }: { person: ReviewedPerson }) {
  return (
    <li data-testid="bootstrap-person">
      <strong>
        {person.given_name} {person.family_name}
      </strong>
      {person.email && <> — {person.email}</>}
      <ul>
        {person.functions.map((f, i) => (
          <li key={`f${i}`}>
            {functionLabel(f.function)}
            {f.department && ` (${f.department})`} depuis le {formatDay(f.since)}
          </li>
        ))}
        {person.capacities.map((c, i) => (
          <li key={`c${i}`}>
            {capacityLabel(c.capacity)} depuis le {formatDay(c.since)}
          </li>
        ))}
      </ul>
    </li>
  )
}

function Answer({
  busy,
  onConfirm,
  onContest,
}: {
  busy: boolean
  onConfirm: () => Promise<void>
  onContest: (reason: string) => Promise<void>
}) {
  const [reason, setReason] = useState('')

  function contest(event: FormEvent) {
    event.preventDefault()
    void onContest(reason)
  }

  return (
    <>
      <div className="form">
        <h2>Tout est conforme</h2>
        <button
          type="button"
          className="button"
          disabled={busy}
          onClick={() => void onConfirm()}
          data-testid="bootstrap-confirm"
        >
          Je confirme : c'est le fichier que j'ai relu
        </button>
      </div>
      <form className="form" onSubmit={contest} data-testid="bootstrap-contest">
        <h2>Quelque chose ne va pas</h2>
        <p>
          Une contestation bloque définitivement cette initialisation et alerte toutes les personnes
          du fichier. Il faudra en exécuter une nouvelle.
        </p>
        <label>
          Motif
          <textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            required
            minLength={3}
            maxLength={500}
            name="reason"
          />
        </label>
        <small>
          Pas de donnée personnelle inutile dans le motif : il est conservé dans le journal d'audit.
        </small>
        <button type="submit" className="button" disabled={busy || reason.trim().length < 3}>
          Contester
        </button>
      </form>
    </>
  )
}
