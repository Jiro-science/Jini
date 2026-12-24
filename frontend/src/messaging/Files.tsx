import { useEffect, useState } from 'react'

import Icon from '../components/Icon'
import SearchBox from '../components/SearchBox'
import { matches } from '../search'
import { attachmentUrl, fetchFiles, type SentFile } from './api'
import { formatWhen } from './dates'
import { failureOf } from './failure'
import { formatSize } from './size'
import Waiting from '../components/Waiting'

type Type = 'all' | 'pdf' | 'image' | 'docx' | 'xlsx'
const TYPES: Record<Type, string> = {
  all: 'Tout',
  pdf: 'PDF',
  image: 'Images',
  docx: 'Word',
  xlsx: 'Excel',
}

const kindOf = (file: SentFile) =>
  file.image || file.kind === 'heic' ? 'Image' : (TYPES[file.kind as Type] ?? file.kind)

/** « Envoyés ici » : les fichiers de la conversation, visibles exactement comme leurs messages. */
export default function Files({
  conversation,
  nameOf,
  onOpen,
}: {
  conversation: string
  nameOf: (id: string) => string
  onOpen: (file: SentFile) => void
}) {
  const [files, setFiles] = useState<SentFile[] | null>(null)
  const [older, setOlder] = useState(false)
  const [query, setQuery] = useState('')
  const [type, setType] = useState<Type>('all')
  const [failure, setFailure] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    fetchFiles(conversation).then(
      (page) => {
        if (!current) return
        setFiles(page.files)
        setOlder(page.has_older)
      },
      (error: unknown) => current && setFailure(failureOf(error)),
    )
    return () => {
      current = false
    }
  }, [conversation])

  function more() {
    fetchFiles(conversation, files?.at(-1)?.seq).then(
      (page) => {
        setFiles((before) => [...(before ?? []), ...page.files])
        setOlder(page.has_older)
      },
      (error: unknown) => setFailure(failureOf(error)),
    )
  }

  const shown = files?.filter(
    (f) =>
      matches(query, f.name) &&
      (type === 'all' || (type === 'image' ? kindOf(f) === 'Image' : f.kind === type)),
  )

  return (
    <section>
      <div className="files-tools">
        <SearchBox
          label="Chercher un document"
          value={query}
          onChange={setQuery}
          testId="file-search"
        />
        <div className="filters" role="group" aria-label="Type de fichier">
          {(Object.keys(TYPES) as Type[]).map((name) => (
            <button
              key={name}
              type="button"
              className="chip"
              aria-pressed={type === name}
              onClick={() => setType(name)}
              data-testid={`file-type-${name}`}
            >
              {TYPES[name]}
            </button>
          ))}
        </div>
      </div>
      <h2>Envoyés ici</h2>
      {failure && (
        <p className="notice" role="alert">
          {failure}
        </p>
      )}
      {!files && !failure && <Waiting />}
      {shown?.length === 0 && (
        <p>{files?.length === 0 ? "Aucun fichier pour l'instant." : 'Aucun fichier trouvé.'}</p>
      )}
      <ul className="sent-files">
        {shown?.map((file) => (
          <li key={file.id} data-testid="sent-file">
            <Icon name={kindOf(file) === 'Image' ? 'camera' : 'files'} />
            <span className="sent-file-main">
              <strong>{file.name}</strong>
              <small>
                {[
                  nameOf(file.author_id),
                  formatWhen(file.at),
                  kindOf(file),
                  formatSize(file.size_bytes),
                ].join(' · ')}
              </small>
            </span>
            <a href={attachmentUrl(file.id)} download={file.name} data-testid="sent-file-download">
              Télécharger
              <span className="sr-only"> {file.name}</span>
            </a>
            <button type="button" onClick={() => onOpen(file)} data-testid="sent-file-open">
              Voir dans la discussion
            </button>
          </li>
        ))}
      </ul>
      {older && (
        <button type="button" className="button secondary" onClick={more}>
          Fichiers plus anciens
        </button>
      )}
    </section>
  )
}
