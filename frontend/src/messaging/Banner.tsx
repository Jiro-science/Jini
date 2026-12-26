import { useState } from 'react'

import Dialog from '../components/Dialog'
import { FormFoot } from '../components/Fields'
import Icon from '../components/Icon'
import { publishBanner, type Message } from './api'
import { formatDate } from './dates'
import { failureOf } from './failure'
import { excerptOf } from './mentions'
import { MessageText } from './text'
import { of } from '../format'

const LENGTH = 280

/** Le bandeau en cours, en haut de la conversation ; le toucher le montre en entier. */
export function BannerLine({
  banner,
  nameOf,
  me,
  onJump,
  onRemove,
}: {
  banner: Message
  nameOf: (id: string) => string
  me: string
  onJump: () => void
  /** Absent : la personne n'a pas le droit de le retirer. */
  onRemove?: () => Promise<unknown>
}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  return (
    <>
      <button
        type="button"
        className="banner-line"
        onClick={() => setOpen(true)}
        data-testid="banner-line"
      >
        <Icon name="megaphone" />
        <span>
          <span className="sr-only">Bandeau : </span>
          {excerptOf(banner.body ?? '', nameOf)}
        </span>
        <Icon name="chevron" />
      </button>
      {open && (
        <Dialog label="Bandeau" onClose={() => setOpen(false)} testId="banner">
          <div className="form banner-full">
            <h2>
              <Icon name="megaphone" /> Bandeau
            </h2>
            <MessageText body={banner.body ?? ''} nameOf={nameOf} me={me} />
            <p className="discreet">
              Bandeau {of(nameOf(banner.author_id))}, {formatDate(banner.at)}
            </p>
            <div className="actions">
              {onRemove && (
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={() => {
                    setBusy(true)
                    void onRemove().finally(() => setOpen(false))
                  }}
                  data-testid="banner-remove"
                >
                  Retirer du haut
                </button>
              )}
              <button
                type="button"
                className="button"
                onClick={() => {
                  setOpen(false)
                  onJump()
                }}
                data-testid="banner-jump"
              >
                Voir dans la discussion
              </button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  )
}

/** Publier une information générale. */
export function BannerForm({
  conversation,
  replaces,
  onPublished,
  onClose,
}: {
  conversation: string
  /** Un bandeau est déjà en haut. */
  replaces: boolean
  onPublished: (message: Message) => void
  onClose: () => void
}) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  async function submit() {
    setBusy(true)
    setFailure(null)
    try {
      onPublished(await publishBanner(conversation, text))
    } catch (error) {
      setFailure(failureOf(error))
      setBusy(false)
    }
  }

  return (
    <Dialog label="Nouveau bandeau" onClose={onClose} testId="new-banner">
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault()
          void submit()
        }}
      >
        <h2>Nouveau bandeau</h2>
        <p className="discreet">
          Une information générale, gardée en haut de la conversation. Tout le monde est prévenu.
        </p>
        <label className="lead-field">
          Information
          <textarea
            required
            data-first
            rows={3}
            maxLength={LENGTH}
            value={text}
            placeholder="Réunion vendredi à 10 h, salle du 2e"
            onChange={(event) => setText(event.target.value)}
            name="banner-text"
          />
          <small>
            {text.length} / {LENGTH}
          </small>
        </label>
        {failure && (
          <p className="notice" role="alert">
            {failure}
          </p>
        )}
        <FormFoot
          outcome={
            replaces
              ? "Il remplace le bandeau d'avant, qui reste dans la discussion et dans « Épinglés »."
              : undefined
          }
          submit="Publier"
          busy={busy}
          missing={!text.trim() && 'Écrivez le texte du bandeau.'}
          testId="banner-publish"
        />
      </form>
    </Dialog>
  )
}
