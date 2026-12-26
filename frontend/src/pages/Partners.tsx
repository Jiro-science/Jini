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
import { CheckList, Choice, FormFoot, Optional, Why } from '../components/Fields'
import FilteredList from '../components/FilteredList'
import NewItem from '../components/NewItem'
import PageHeader from '../components/PageHeader'
import { RecordRow, RecordSheet } from '../components/Records'
import { formatDay } from '../format'
import { PARTNER_LABELS } from '../labels'
import SignedOut from '../components/SignedOut'
import { show } from '../memory'
import Waiting from '../components/Waiting'

// Partenaires (SPEC §6.I) : la direction crée les fiches ; le référent fait avancer le statut,
// avec un pourquoi ; les autres suivent et commentent. « Signé » vient de la signature : depuis
// la fiche, « Envoyer à la signature » ouvre une demande liée.

const TONE: Record<string, string> = {
  targeted: '',
  in_discussion: 'info',
  to_sign: 'attente',
  signed: 'ok',
  ended: '',
}

// Les étapes d'un partenariat, dans l'ordre.
const STAGES: Record<string, string> = {
  targeted: 'Ciblés',
  in_discussion: 'En discussion',
  to_sign: 'À signer',
  signed: 'Signés',
  ended: 'Terminés',
}

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'partner_refused')
      return 'Refusé : la direction crée les fiches, avec un référent qui pourra les voir.'
    if (error.code === 'partner_status_refused') return 'Seul le référent change le statut.'
    if (error.code === 'partner_unknown_reference') return 'Un pôle ou le référent n’existe plus.'
    if (error.status === 422) return 'Vérifiez les champs : nom, pourquoi et référent.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

type State =
  | { type: 'loading' }
  | { type: 'ready'; list: PartnerList }
  | { type: 'signed-out' }
  | { type: 'forbidden' }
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
    show(
      () => fetchPartners(controller.signal),
      (list) => setState({ type: 'ready', list }),
    ).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof NotSignedInError) setState({ type: 'signed-out' })
      else if (error instanceof ApiError && error.status === 403) setState({ type: 'forbidden' })
      else setState({ type: 'error' })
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
            <NewItem
              label="Nouveau partenaire"
              testId="partner-new"
              done="Le partenaire est ajouté."
              failure={failure}
            >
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
      {state.type === 'loading' && <Waiting />}
      {state.type === 'signed-out' && <SignedOut />}
      {state.type === 'forbidden' && <p role="alert">Les partenaires ne vous sont pas ouverts.</p>}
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
              <FilteredList
                rows={state.list.partners}
                text={(line) => `${line.name} ${line.referent} ${line.departments.join(' ')}`}
                placeholder="Chercher un partenaire"
                all="Tous"
                kinds={Object.entries(STAGES).map(([key, label]) => ({
                  key,
                  label,
                  keeps: (line: PartnerList['partners'][number]) => line.status === key,
                }))}
                label="Filtrer par étape"
                testId="partner-filters"
                listTestId="partners"
              >
                {(line) => (
                  <RecordRow
                    key={line.id}
                    testId="partner"
                    title={line.name}
                    note={[line.referent, ...line.departments].join(' · ')}
                    dateLabel="Mis à jour le"
                    date={formatDay(line.updated_at.slice(0, 10))}
                    status={status(line.status)}
                    onOpen={() => void open(line.id)}
                  />
                )}
              </FilteredList>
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
          <Choice
            legend="Nouveau statut"
            name="next"
            value={next}
            onChange={setNext}
            options={detail.next_statuses.map((code) => ({
              value: code,
              label: PARTNER_LABELS[code] ?? code,
            }))}
            testId="partner-next"
          />
          <Why value={reason} onChange={setReason} testId="partner-reason" />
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
              {formatDay(item.at.slice(0, 10))} : {PARTNER_LABELS[item.status] ?? item.status},{' '}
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
              <strong>{item.author}</strong>, {formatDay(item.at.slice(0, 10))} : {item.body}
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
    <form className="form" data-testid="partner-create" onSubmit={(e) => void submit(e)}>
      <h2>Nouveau partenaire</h2>
      <label className="lead-field">
        Nom du partenaire
        <input
          name="name"
          required
          minLength={2}
          maxLength={160}
          placeholder="Ex. : Garage du Port"
          data-first
        />
      </label>
      <label>
        Pourquoi ce partenariat
        <textarea name="reason" required minLength={3} maxLength={2000} />
      </label>
      <Choice
        legend="Où en est-on ?"
        name="status"
        defaultValue="targeted"
        options={['targeted', 'in_discussion'].map((value) => ({
          value,
          label: PARTNER_LABELS[value] ?? value,
        }))}
      />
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
      {list.departments.length > 0 && (
        <CheckList
          legend="Pôles concernés"
          options={list.departments}
          value={departments}
          onChange={setDepartments}
        />
      )}
      <Optional label="Ajouter un contact" testId="partner-contact">
        <label>
          Contact chez le partenaire
          <input name="contact" maxLength={300} placeholder="Nom et téléphone" />
        </label>
      </Optional>
      <FormFoot
        outcome="Les membres des pôles choisis verront la fiche."
        submit="Créer la fiche"
        testId="partner-create-send"
      />
    </form>
  )
}
