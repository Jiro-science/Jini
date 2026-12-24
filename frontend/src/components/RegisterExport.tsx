import { useState, type FormEvent } from 'react'

import { FormFoot } from './Fields'
import { ApiError, exportRegister } from '../api'

// Export Excel chiffré du registre (SPEC §6.B) : fondateurs seulement, vrai chiffrement par mot
// de passe. Le mot de passe est choisi ici, envoyé une fois et jamais conservé : il faudra le
// transmettre à part (jamais dans le même message que le fichier).

export default function RegisterExport() {
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<'done' | 'mismatch' | 'refused' | 'error' | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (password !== confirm) {
      setResult('mismatch')
      return
    }
    setBusy(true)
    setResult(null)
    try {
      const blob = await exportRegister(password)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `jini-registre-${new Date().toISOString().slice(0, 10)}.xlsx`
      link.click()
      URL.revokeObjectURL(url)
      setPassword('')
      setConfirm('')
      setResult('done')
    } catch (error) {
      setResult(error instanceof ApiError && error.status === 403 ? 'refused' : 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="form" onSubmit={submit} data-testid="register-export">
      <h2>Exporter le registre</h2>
      <p>
        Un Excel chiffré, qui s'ouvre avec le mot de passe que vous choisissez ici (12 caractères au
        moins). Jini ne le garde pas : notez-le et transmettez-le à part.
      </p>
      <label>
        Mot de passe du fichier
        <input
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={12}
          maxLength={128}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
        />
      </label>
      <label>
        Confirmer le mot de passe
        <input
          name="confirm"
          type="password"
          autoComplete="new-password"
          value={confirm}
          onChange={(event) => setConfirm(event.target.value)}
          required
        />
      </label>
      <FormFoot
        outcome="L'export est noté dans le journal."
        submit="Télécharger le registre"
        busy={busy}
        testId="register-export-submit"
      />
      {result === 'done' && <p role="status">Fichier téléchargé.</p>}
      {result === 'mismatch' && <p role="alert">Les deux mots de passe diffèrent.</p>}
      {result === 'refused' && (
        <p role="alert">Export réservé aux fondateurs, avec une authentification récente.</p>
      )}
      {result === 'error' && <p role="alert">Une erreur est survenue. Réessayez.</p>}
    </form>
  )
}
