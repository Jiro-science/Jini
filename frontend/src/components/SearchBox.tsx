import Icon from './Icon'

/** Champ de recherche ; Entrée ouvre le premier résultat. */
export default function SearchBox({
  label,
  value,
  onChange,
  onSubmit,
  testId,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  onSubmit?: () => void
  testId: string
}) {
  return (
    <form
      className="search-box"
      role="search"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit?.()
      }}
    >
      <Icon name="search" />
      <input
        type="search"
        aria-label={label}
        placeholder={label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        data-testid={testId}
      />
    </form>
  )
}
