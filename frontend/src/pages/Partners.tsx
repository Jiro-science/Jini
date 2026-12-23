import { useEffect, useState, type FormEvent } from 'react'

import {
  ApiError,
  commentPartner,
  createPartner,
  fetchPartner,
  fetchPartners,
  movePartner,
  NotSignedInError,
  type PartnerDetail,
  type PartnerList,
} from '../api'
import Help from '../components/Help'
import NewItem from '../components/NewItem'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import { formatDay } from '../format'
import { PARTNER_LABELS } from '../labels'

// Partenaires (SPEC §6.I) : la direction crée les fiches ; le référent fait avancer le statut,
// avec un pourquoi ; les autres suivent et commentent. « Signé » vient de la signature : depuis
// la fiche, « Envoyer à la signature » ouvre une demande liée.

const TONE: Record<string, string> = {
  targeted: '',
  in_discussion: 'info',
  to_sign: 'attente',
  signed: 'ok',
  ended: 'ko',
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'partner_refused')
      return 'Refusé : la direction crée les fiches, avec un référent qui pourra les voir.'
    if (error.code === 'partner_status_refused') return 'Seul le référent change le statut.'
    if (error.code === 'partner_unknown_reference') return 'Un pôle ou le référent n’existe plus.'
    if (error.status === 422) return 'Vérifiez les champs : nom, pourquoi et référent.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; list: PartnerList }
  | { type: 'signed-out' }
  | { type: 'error' }

function status(code: string) {
  return { label: PARTNER_LABELS[code] ?? code, tone: TONE[code], testId: 'partner-status' }
}

export default function Partners() {
  const [state, setState] = useState<State>({ type: 'loading' })
  const [failure, setFailure] = useState<string | null>(null)
  const [detail, setDetail] = useState<PartnerDetail | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchPartners(controller.signal)
      .then((list) => setState({ type: 'ready', list }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState(error instanceof NotSignedInError ? { type: 'signed-out' } : { type: 'error' })
      })
    return () => controller.abort()
  }, [])

  async function run(action: () => Promise<unknown>, reopen?: string): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      setState({ type: 'ready', list: await fetchPartners() })
      if (reopen) setDetail(await fetchPartner(reopen))
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  async function open(id: string) {
    setFailure(null)
    try {
      setDetail(await fetchPartner(id))
    } catch (error) {
      setFailure(message(error))
    }
  }

  return (
    <main className="page">
      <PageHeader
        title="Partenaires"
        help={<Help section="partenaires" />}
        lead="Les partenariats en cours, de la première prise de contact à la signature."
        action={
          state.type === 'ready' &&
          state.list.can_create && (
            <NewItem label="Nouveau partenaire" testId="partner-new" failure={failure}>
              {(closing) => (
                <CreateForm
                  list={state.list}
                  onSubmit={closing((body: Record<string, unknown>) =>
                    run(() => createPartner(body)),
                  )}
                />
              )}
            </NewItem>
          )
        }
      />
      {state.type === 'loading' && <p role="status">Chargement…</p>}
      {state.type === 'signed-out' && <p data-testid="signed-out">Vous n'êtes pas connecté.</p>}
      {state.type === 'error' && <p role="alert">Une erreur est survenue.</p>}
      {failure && !detail && (
        <p role="alert" className="notice" data-testid="partner-error">
          {failure}
        </p>
      )}
      {state.type === 'ready' && (
        <>
          {state.list.partners.length === 0 && <p>Aucun partenaire pour l’instant.</p>}
          {state.list.partners.length > 0 && (
            <div className="panel">
              <ul className="records" data-testid="partners">
                {state.list.partners.map((line) => (
                  <RecordRow
                    key={line.id}
                    testId="partner"
                    title={line.name}
                    note={[line.referent, ...line.departments].join(' · ')}
                    date={formatDay(line.updated_at.slice(0, 10))}
                    status={status(line.status)}
                    onOpen={() => void open(line.id)}
                  />
                ))}
              </ul>
            </div>
          )}
        </>
      )}
      {detail && (
        <PartnerSheet
          detail={detail}
          failure={failure}
          onRun={(action) => run(action, detail.id)}
          onClose={() => {
            setFailure(null)
            setDetail(null)
          }}
        />
      )}
    </main>
  )
}

function PartnerSheet({
  detail,
  failure,
  onRun,
  onClose,
}: {
  detail: PartnerDetail
  failure: string | null
  onRun: (action: () => Promise<unknown>) => Promise<boolean>
  onClose: () => void
}) {
  const [next, setNext] = useState('')
  const [reason, setReason] = useState('')
  const [comment, setComment] = useState('')

  async function move(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (await onRun(() => movePartner(detail.id, next, reason.trim()))) {
      setNext('')
      setReason('')
    }
  }

  async function say(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (await onRun(() => commentPartner(detail.id, comment.trim()))) setComment('')
  }

  return (
    <RecordSheet
      testId="partner-sheet"
      title={detail.name}
      status={status(detail.status)}
      failure={failure}
      onClose={onClose}
      facts={[
        ['Pourquoi', detail.reason],
        ['Référent', detail.referent],
        ['Pôles', detail.departments.join(', ')],
        ['Contact', detail.contact],
      ]}
      actions={
        detail.can_send_for_signature && (
          <div className="actions">
            <a
              className="button"
              href={`/signatures?partenaire=${encodeURIComponent(detail.id)}`}
              data-testid="partner-sign"
            >
              Envoyer à la signature
            </a>
          </div>
        )
      }
    >
      {detail.next_statuses.length > 0 && (
        <form className="card form" data-testid="partner-move" onSubmit={(e) => void move(e)}>
          <label>
            Nouveau statut
            <select
              value={next}
              required
              onChange={(e) => setNext(e.target.value)}
              data-testid="partner-next"
            >
              <option value="">Choisir…</option>
              {detail.next_statuses.map((code) => (
                <option key={code} value={code}>
                  {PARTNER_LABELS[code] ?? code}
                </option>
              ))}
            </select>
          </label>
          <label>
            Pourquoi
            <input
              value={reason}
              required
              minLength={3}
              maxLength={1000}
              onChange={(e) => setReason(e.target.value)}
              data-testid="partner-reason"
            />
          </label>
          <button type="submit" className="button" data-testid="partner-move-send">
            Changer le statut
          </button>
        </form>
      )}
      <section>
        <h3>Historique</h3>
        <ul data-testid="partner-history">
          {detail.history.map((item, index) => (
            <li key={index}>
              {formatDay(item.at.slice(0, 10))} : {PARTNER_LABELS[item.status] ?? item.status},{' '}
              {item.by ?? 'par la signature électronique'} ({item.reason})
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3>Commentaires</h3>
        {detail.comments.length === 0 && <p>Aucun commentaire.</p>}
        <ul data-testid="partner-comments">
          {detail.comments.map((item, index) => (
            <li key={index}>
              <strong>{item.author}</strong>, {formatDay(item.at.slice(0, 10))} : {item.body}
            </li>
          ))}
        </ul>
        <form className="form" onSubmit={(e) => void say(e)}>
          <label>
            Ajouter un commentaire
            <textarea
              value={comment}
              required
              maxLength={2000}
              onChange={(e) => setComment(e.target.value)}
              data-testid="partner-comment"
            />
          </label>
          <button type="submit" className="button secondary" data-testid="partner-comment-send">
            Commenter
          </button>
        </form>
      </section>
    </RecordSheet>
  )
}

function CreateForm({
  list,
  onSubmit,
}: {
  list: PartnerList
  onSubmit: (body: Record<string, unknown>) => Promise<unknown>
}) {
  const [departments, setDepartments] = useState<string[]>([])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    await onSubmit({
      name: String(form.get('name') ?? '').trim(),
      contact: String(form.get('contact') ?? '').trim() || null,
      reason: String(form.get('reason') ?? '').trim(),
      referent_id: String(form.get('referent') ?? ''),
      status: String(form.get('status') ?? 'targeted'),
      department_ids: departments,
    })
  }

  return (
    <form className="card form" data-testid="partner-create" onSubmit={(e) => void submit(e)}>
      <h2>Nouveau partenaire</h2>
      <label>
        Nom
        <input name="name" required minLength={2} maxLength={160} />
      </label>
      <label>
        Pourquoi ce partenariat
        <textarea name="reason" required minLength={3} maxLength={2000} />
      </label>
      <label>
        Contact chez le partenaire (facultatif)
        <input name="contact" maxLength={300} placeholder="Nom et téléphone" />
      </label>
      <label>
        Référent
        <select name="referent" required data-testid="partner-referent">
          <option value="">Choisir…</option>
          {list.people.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Où en est-on
        <select name="status" defaultValue="targeted">
          <option value="targeted">{PARTNER_LABELS.targeted}</option>
          <option value="in_discussion">{PARTNER_LABELS.in_discussion}</option>
        </select>
      </label>
      {list.departments.length > 0 && (
        <fieldset className="card">
          <legend>Pôles concernés (leurs membres verront la fiche)</legend>
          {list.departments.map((d) => (
            <label key={d.id} className="check">
              <input
                type="checkbox"
                checked={departments.includes(d.id)}
                onChange={() =>
                  setDepartments(
                    departments.includes(d.id)
                      ? departments.filter((id) => id !== d.id)
                      : [...departments, d.id],
                  )
                }
              />{' '}
              {d.name}
            </label>
          ))}
        </fieldset>
      )}
      <button type="submit" className="button" data-testid="partner-create-send">
        Créer la fiche
      </button>
    </form>
  )
}
