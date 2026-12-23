import { useEffect, useState } from 'react'

import Dialog from '../components/Dialog'
import ReasonForm from '../components/ReasonForm'
import {
  attachmentUrl,
  closeReport,
  fetchReport,
  fetchReports,
  type Report,
  type ReportLine,
} from './api'
import Card from './Card'
import { formatDate } from './dates'
import { MessageText } from './text'

/** Messages signalés confiés à cette personne. Chaque lecture est notée au journal. */
export default function Reports({
  nameOf,
  me,
  onClose,
  onChanged,
}: {
  nameOf: (id: string) => string
  me: string
  onClose: () => void
  onChanged: () => void
}) {
  const [lines, setLines] = useState<ReportLine[] | null>(null)
  const [report, setReport] = useState<Report | null>(null)
  const [failure, setFailure] = useState(false)

  useEffect(() => {
    fetchReports().then(
      ({ reports }) => setLines(reports),
      () => setFailure(true),
    )
  }, [])

  return (
    <Dialog label="Messages signalés" variant="panel" onClose={onClose} testId="reports">
      <div className="sheet">
        <div className="sheet-body conversation-details">
          <h2>Messages signalés</h2>
          {failure && (
            <p className="notice" role="alert">
              Ce n'est pas passé. Réessayez dans un instant.
            </p>
          )}
          {!report && (
            <>
              <p>Ouvrir un signalement est noté au journal de sécurité.</p>
              {lines?.length === 0 && <p>Aucun signalement.</p>}
              <ul className="pinned-list">
                {lines?.map((line) => (
                  <li key={line.id}>
                    <button
                      type="button"
                      onClick={() =>
                        void fetchReport(line.id).then(setReport, () => setFailure(true))
                      }
                      data-testid="report-line"
                    >
                      <strong>Signalé le {formatDate(line.reported_at)}</strong>
                      <span className={line.closed_at ? 'pill ok' : 'pill attente'}>
                        {line.closed_at ? 'Traité' : 'À traiter'}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
          {report && (
            <>
              <p>
                Signalé par {nameOf(report.reporter_id)} : {report.reason}
              </p>
              <ol className="reported-messages">
                {report.messages.map((m, i) => (
                  <li
                    key={i}
                    className={m.reported ? 'reported' : undefined}
                    data-testid="reported-message"
                  >
                    <strong>{nameOf(m.author_id)}</strong> <small>{formatDate(m.at)}</small>
                    {m.title && <h3 className="message-title">{m.title}</h3>}
                    {m.body === null ? (
                      <p className="message-deleted">Message effacé</p>
                    ) : (
                      <MessageText body={m.body} nameOf={nameOf} me={me} />
                    )}
                    {m.replaced.length > 0 && (
                      <details open data-testid="report-replaced">
                        <summary>Message corrigé : texte d'avant</summary>
                        <ul>
                          {m.replaced.map((old, n) => (
                            <li key={n}>
                              <small>Remplacé le {formatDate(old.replaced_at)}</small>
                              {old.title && <h3 className="message-title">{old.title}</h3>}
                              {old.body === null ? (
                                <p className="message-deleted">Texte effacé</p>
                              ) : (
                                <MessageText body={old.body} nameOf={nameOf} me={me} />
                              )}
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}
                    {m.card && <Card content={m.card.content} />}
                    {m.options.length > 0 && <p>Choix proposés : {m.options.join(', ')}</p>}
                    {m.attachments.map((file) => (
                      <a
                        key={file.id}
                        href={attachmentUrl(file.id)}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {file.name}
                      </a>
                    ))}
                  </li>
                ))}
              </ol>
              {report.closed_at ? (
                <p>
                  Traité le {formatDate(report.closed_at)} : {report.outcome}
                </p>
              ) : (
                <ReasonForm
                  label="Suite donnée"
                  name="outcome"
                  submit="Clore le signalement"
                  testId="report-close"
                  onBack={() => setReport(null)}
                  onSubmit={async (outcome) => {
                    try {
                      await closeReport(report.id, outcome)
                      setLines((await fetchReports()).reports)
                      onChanged()
                      return true
                    } catch {
                      setFailure(true)
                      return false
                    }
                  }}
                />
              )}
            </>
          )}
        </div>
      </div>
    </Dialog>
  )
}
