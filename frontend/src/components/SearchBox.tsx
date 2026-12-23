import Icon from './Icon'

/** Champ de recherche ; Entrée ouvre le premier résultat. */
export default function SearchBox({
  label,
  placeholder = label,
  value,
  onChange,
  onSubmit,
  testId,
}: {
  label: string
  /** Texte plus court dans le champ, quand la place manque. */
  placeholder?: string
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
        placeholder={placeholder}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        data-testid={testId}
      />
    </form>
  )
}
