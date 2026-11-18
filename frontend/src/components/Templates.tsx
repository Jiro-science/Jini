import { useEffect, useState } from 'react'

import { ApiError, fetchTemplates, publishTemplate, type DocumentTemplate } from '../api'

// Modèles de documents (SPEC §6.H, RG-28) : le Président publie une version, avec un pourquoi ;
// une version citant une décision du registre (relecture juridique) est « validée », sinon les
// documents portent « PROVISOIRE, à valider ». Les variables {{ … }} sont remplies par Jini.

function message(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 'template_invalid') return 'Variable inconnue ou texte trop court/long.'
    if (error.code === 'reauthentication_required')
      return 'Action sensible : reconnectez-vous avec votre passkey, puis recommencez.'
    if (error.status === 403) return 'Seul le Président publie un modèle.'
  }
  return 'Une erreur est survenue. Réessayez dans un instant.'
}

export default function Templates({ canManage }: { canManage: boolean }) {
  const [templates, setTemplates] = useState<DocumentTemplate[]>([])
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchTemplates(controller.signal)
      .then(setTemplates)
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  if (templates.length === 0) return null

  async function save(body: Record<string, unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await publishTemplate(body)
      setTemplates(await fetchTemplates())
      return true
    } catch (error) {
      setFailure(message(error))
      return false
    }
  }

  return (
    <section data-testid="templates">
      <h2>Modèles de documents</h2>
      <p className="subtitle">
        Jini remplit ces modèles (noms, actions, prix, totaux) ; un modèle non validé porte «
        PROVISOIRE ».
      </p>
      {failure && (
        <p role="alert" className="notice">
          {failure}
        </p>
      )}
      <ul className="list">
        {templates.map((t) => (
          <Template key={t.key} template={t} canManage={canManage} save={save} />
        ))}
      </ul>
    </section>
  )
}

function Template({
  template,
  canManage,
  save,
}: {
  template: DocumentTemplate
  canManage: boolean
  save: (body: Record<string, unknown>) => Promise<boolean>
}) {
  const [open, setOpen] = useState(false)
  const [body, setBody] = useState(template.body)
  const [rationale, setRationale] = useState('')
  return (
    <li data-testid="template">
      <div>
        <strong>{template.title}</strong>{' '}
        <span className={template.validated ? 'pill ok' : 'pill attente'}>
          {template.validated ? 'Validé' : 'Provisoire'}
        </span>{' '}
        <small>{template.version === 0 ? 'modèle de départ' : `version ${template.version}`}</small>
      </div>
      {canManage && !open && (
        <button type="button" className="button secondary" onClick={() => setOpen(true)}>
          Modifier
        </button>
      )}
      {open && (
        <div className="form">
          <small>Variables : {template.variables.map((v) => `{{ ${v} }}`).join(', ')}</small>
          <textarea rows={12} value={body} onChange={(e) => setBody(e.target.value)} />
          <label>
            Pourquoi
            <input value={rationale} onChange={(e) => setRationale(e.target.value)} />
          </label>
          <div className="actions">
            <button
              type="button"
              className="button"
              onClick={() =>
                void save({ key: template.key, body, rationale }).then((ok) => ok && setOpen(false))
              }
            >
              Publier la version
            </button>
            <button type="button" className="button secondary" onClick={() => setOpen(false)}>
              Annuler
            </button>
          </div>
        </div>
      )}
    </li>
  )
}
