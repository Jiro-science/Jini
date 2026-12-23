import { useCallback, useEffect, useState } from 'react'

import { uploadFile } from '../api'
import Dialog from '../components/Dialog'
import SearchBox from '../components/SearchBox'
import { square } from '../components/square'
import { matches } from '../search'
import {
  addMember,
  changeTeam,
  closeTeam,
  excludeMember,
  fetchChannels,
  removeMember,
  setTeamLogo,
  setTeamOwner,
  setTeamRule,
  type ChannelLine,
  type Contact,
  type Overview,
  type Team,
} from './api'
import CloseChannel from './CloseChannel'
import ColorChoice from './ColorChoice'
import { failureOf } from './failure'
import { fullName } from './names'
import { PersonFace, PersonName, TeamLogo } from './people'
import { ruleLabel } from './rule'
import { ChangeRule, ExcludeForm, Exclusions } from './TeamRule'

/** Une équipe : ses membres pour tous, ses réglages pour ses propriétaires. */
export default function TeamSettings({
  team,
  overview,
  people,
  nameOf,
  onClose,
  onLeft,
  onChanged,
}: {
  team: Team
  overview: Overview
  people: ReadonlyMap<string, Contact>
  nameOf: (id: string) => string
  onClose: () => void
  onLeft: () => void
  onChanged: () => Promise<unknown>
}) {
  const [failure, setFailure] = useState<string | null>(null)
  const [name, setName] = useState(team.name)
  const [query, setQuery] = useState('')
  const [channels, setChannels] = useState<ChannelLine[] | null>(null)
  const [asking, setAsking] = useState<'leave' | 'close' | null>(null)
  const [changingRule, setChangingRule] = useState(false)
  const [excluding, setExcluding] = useState<string | null>(null)

  const loadChannels = useCallback(
    () =>
      team.owner
        ? fetchChannels(team.id).then((found) => setChannels(found.channels))
        : Promise.resolve(),
    [team.id, team.owner],
  )
  useEffect(() => {
    loadChannels().catch(() => undefined)
  }, [loadChannels])

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setFailure(null)
    try {
      await action()
      await Promise.all([onChanged(), loadChannels()])
      return true
    } catch (error) {
      setFailure(failureOf(error))
      return false
    }
  }

  const chooseWho = (title: string, key: 'members_create' | 'members_call', testId: string) => (
    <fieldset className="levels">
      <legend>{title}</legend>
      {[true, false].map((everyone) => (
        <label className="check" key={String(everyone)}>
          <input
            type="radio"
            name={key}
            checked={team[key] === everyone}
            onChange={() => void run(() => changeTeam(team.id, { [key]: everyone }))}
            data-testid={`${testId}-${everyone ? 'members' : 'owners'}`}
          />
          {everyone ? 'Tous les membres' : 'Seulement les propriétaires'}
        </label>
      ))}
    </fieldset>
  )

  const candidates = query.trim()
    ? overview.people
        .filter((p) => p.member && !team.members.includes(p.id) && matches(query, fullName(p)))
        .slice(0, 6)
    : []
  const members = [...team.members].sort(
    (a, b) =>
      Number(team.owners.includes(b)) - Number(team.owners.includes(a)) ||
      nameOf(a).localeCompare(nameOf(b), 'fr'),
  )

  return (
    <Dialog label="Réglages de l'équipe" variant="panel" onClose={onClose} testId="team-settings">
      <div className="sheet">
        <div className="sheet-body conversation-details">
          <h2>{team.name}</h2>
          <p className="discreet">
            {team.kind !== 'shared'
              ? "Jini tient cette équipe à jour d'après les fonctions de chacun."
              : team.owner
                ? 'Vous êtes propriétaire de cette équipe.'
                : 'Ses propriétaires gèrent cette équipe.'}
          </p>
          {failure && (
            <p className="notice" role="alert">
              {failure}
            </p>
          )}

          {team.can_manage && !team.closed && (
            <section>
              <h3>Logo et nom</h3>
              <div className="logo-choice">
                <TeamLogo team={team} />
                <div className="actions">
                  <label className="button secondary photo-pick">
                    {team.logo ? "Changer l'image" : 'Choisir une image'}
                    <input
                      type="file"
                      accept="image/jpeg,image/png"
                      onChange={(event) => {
                        const file = event.target.files?.[0]
                        event.target.value = ''
                        if (!file) return
                        void run(async () => {
                          const image = await square(file, 1 / 2).catch(() => null)
                          if (image) await setTeamLogo(team.id, (await uploadFile(image)).id)
                        })
                      }}
                      data-testid="team-logo-file"
                    />
                  </label>
                  {team.logo && (
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => void run(() => setTeamLogo(team.id, null))}
                      data-testid="team-logo-remove"
                    >
                      Retirer
                    </button>
                  )}
                </div>
              </div>
              <p className="discreet">PNG ou JPG. Sans image, l'initiale reste.</p>
              {!team.logo && (
                <ColorChoice
                  color={team.color}
                  onChange={(color) => void run(() => changeTeam(team.id, { color }))}
                />
              )}
              <form
                onSubmit={(event) => {
                  event.preventDefault()
                  void run(() => changeTeam(team.id, { name }))
                }}
              >
                <label>
                  Nom
                  <input
                    required
                    maxLength={80}
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    name="team-name"
                  />
                </label>
                {name.trim() !== team.name && (
                  <button type="submit" data-testid="team-rename">
                    Renommer
                  </button>
                )}
              </form>
              {chooseWho('Qui peut créer des canaux ?', 'members_create', 'who-creates')}
              {chooseWho('Qui peut écrire @équipe et @canal ?', 'members_call', 'who-calls')}
            </section>
          )}

          {team.kind === 'shared' &&
            (team.rule || (team.can_change_rule && overview.team_rules.length > 0)) && (
              <section>
                <h3>Qui en fait partie ?</h3>
                <p data-testid="team-rule-now">
                  {team.rule ? (
                    <>
                      <strong>Automatique</strong> · {ruleLabel(team.rule)}
                    </>
                  ) : (
                    'Les personnes ajoutées par ses propriétaires.'
                  )}
                </p>
                {team.can_change_rule && !team.closed && (
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setChangingRule(true)}
                    data-testid="rule-change"
                  >
                    Changer
                  </button>
                )}
              </section>
            )}

          <section>
            <h3>Membres · {team.members.length}</h3>
            {team.can_manage && !team.closed && (
              <div className="add-member">
                <SearchBox
                  label="Ajouter une personne"
                  value={query}
                  onChange={setQuery}
                  testId="member-search"
                />
                <ul className="participants">
                  {candidates.map((p) => (
                    <li key={p.id}>
                      <PersonFace person={p} />
                      <span>{fullName(p)}</span>
                      <button
                        type="button"
                        onClick={() =>
                          void run(() => addMember(team.id, p.id)).then((ok) => ok && setQuery(''))
                        }
                        data-testid="member-add"
                      >
                        Ajouter
                        <span className="sr-only"> {fullName(p)}</span>
                      </button>
                    </li>
                  ))}
                  {query.trim() && candidates.length === 0 && (
                    <li className="discreet">Personne à ajouter à ce nom.</li>
                  )}
                </ul>
              </div>
            )}
            <ul className="participants">
              {members.map((id) => {
                const owner = team.owners.includes(id)
                return (
                  <li key={id} data-testid="member">
                    <PersonFace person={people.get(id)} />
                    <span>
                      <PersonName id={id} name={nameOf(id)} />
                      {owner && <small className="person-status">Propriétaire</small>}
                    </span>
                    {team.can_manage && !team.closed && (
                      <>
                        <button
                          type="button"
                          onClick={() => void run(() => setTeamOwner(team.id, id, !owner))}
                          data-testid={owner ? 'owner-remove' : 'owner-add'}
                        >
                          {owner ? 'Redevient membre' : 'Nommer propriétaire'}
                          <span className="sr-only"> : {nameOf(id)}</span>
                        </button>
                        {id !== overview.me && !team.by_rule.includes(id) && (
                          <button
                            type="button"
                            onClick={() => void run(() => removeMember(team.id, id))}
                            data-testid="member-remove"
                          >
                            Retirer
                            <span className="sr-only"> {nameOf(id)}</span>
                          </button>
                        )}
                      </>
                    )}
                    {team.can_exclude && id !== overview.me && team.by_rule.includes(id) && (
                      <button
                        type="button"
                        onClick={() => setExcluding(id)}
                        data-testid="member-exclude"
                      >
                        Exclure…
                        <span className="sr-only"> {nameOf(id)}</span>
                      </button>
                    )}
                  </li>
                )
              })}
            </ul>
          </section>

          {team.can_exclude && (
            <Exclusions team={team} mark={team.members.join()} nameOf={nameOf} run={run} />
          )}

          {channels && (
            <section>
              <h3>Canaux · {channels.length}</h3>
              <ul className="participants">
                {channels.map((c) => (
                  <li key={c.id} className="channel-setting" data-testid="channel-setting">
                    <span className="channel-about">
                      <strong>{c.name}</strong>
                      <small className="person-status">
                        {c.general
                          ? "Toute l'équipe · ne se ferme pas"
                          : c.private
                            ? [
                                'Privé',
                                `${c.members} ${c.members > 1 ? 'personnes' : 'personne'}`,
                                c.owners.length > 0 &&
                                  `propriétaire : ${c.owners.map(nameOf).join(', ')}`,
                              ]
                                .filter(Boolean)
                                .join(' · ')
                            : "Toute l'équipe"}
                        {c.closed && ' · fermé'}
                      </small>
                    </span>
                    {!c.general && !team.closed && (
                      <CloseChannel
                        channel={c.id}
                        name={c.name}
                        closed={c.closed}
                        restricted={c.private}
                        run={run}
                      />
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {(team.can_leave || team.can_manage) && (
            <section className="team-end">
              {asking === null && (
                <div className="actions">
                  {team.can_leave && (
                    <button
                      type="button"
                      onClick={() => setAsking('leave')}
                      data-testid="team-leave"
                    >
                      Quitter l'équipe
                    </button>
                  )}
                  {team.can_manage &&
                    (team.closed ? (
                      <button
                        type="button"
                        onClick={() => void run(() => closeTeam(team.id, false))}
                        data-testid="team-reopen"
                      >
                        Rouvrir l'équipe
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setAsking('close')}
                        data-testid="team-close"
                      >
                        Fermer l'équipe
                      </button>
                    ))}
                </div>
              )}
              {asking !== null && (
                <>
                  <p>
                    {asking === 'close'
                      ? 'Ses membres pourront encore la lire, plus y écrire. Rien n’est effacé, et vous pourrez la rouvrir.'
                      : 'Vous ne lirez plus ses canaux, y compris ses canaux privés, sauf si on vous y ajoute à nouveau.'}
                  </p>
                  <div className="actions">
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => setAsking(null)}
                    >
                      Annuler
                    </button>
                    <button
                      type="button"
                      className="button danger"
                      onClick={() =>
                        void (asking === 'close'
                          ? run(() => closeTeam(team.id, true)).then((ok) => ok && setAsking(null))
                          : removeMember(team.id, overview.me).then(onLeft, (error: unknown) =>
                              setFailure(failureOf(error)),
                            ))
                      }
                      data-testid="team-end-confirm"
                    >
                      {asking === 'close' ? "Fermer l'équipe" : "Quitter l'équipe"}
                    </button>
                  </div>
                </>
              )}
            </section>
          )}
        </div>
      </div>
      {changingRule && (
        <ChangeRule
          team={team}
          overview={overview}
          onSave={(rule) => run(() => setTeamRule(team.id, rule))}
          onClose={() => setChangingRule(false)}
        />
      )}
      {excluding !== null && (
        <ExcludeForm
          name={nameOf(excluding)}
          onSave={(reason) => run(() => excludeMember(team.id, excluding, reason))}
          onClose={() => setExcluding(null)}
        />
      )}
    </Dialog>
  )
}
