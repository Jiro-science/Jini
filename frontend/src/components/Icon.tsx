// Pictogrammes de l'interface : un trait, une seule taille, toujours à côté d'un texte (donc masqués
// aux lecteurs d'écran). Dessinés ici plutôt que tirés d'une dépendance.
const PATHS = {
  home: 'M3.5 10.8 12 4l8.5 6.8V19a1.5 1.5 0 0 1-1.5 1.5h-4.2v-5.7H9.2v5.7H5A1.5 1.5 0 0 1 3.5 19Z',
  capital: 'M11 4.2A8.3 8.3 0 1 0 19.8 13H11ZM14.5 3.7a7.3 7.3 0 0 1 5.8 5.8h-5.8Z',
  finances:
    'M6.5 4h11a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3h-11a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3ZM8 15.5v-3M12 15.5v-7M16 15.5v-5',
  expenses: 'M6 3.5h12v17l-2.4-1.6-2.4 1.6-1.2-.9-1.2.9-2.4-1.6L6 20.5ZM9.3 8.5h5.4M9.3 12.3h5.4',
  documents: 'M4 6.5a2 2 0 0 1 2-2h3.6l2 2.3H18a2 2 0 0 1 2 2v8.7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z',
  signatures: 'M4 20h16M6 16.2l.8-3.6L15.5 4l2.8 2.8-8.7 8.7Z',
  company: 'M5 20.5V4.5h8.5v16M13.5 9.5H19v11M3.5 20.5h17M8 8.5h2.5M8 12.5h2.5M8 16.5h2.5',
  directory: 'M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4',
  settings:
    'M4 7.5h9M17 7.5h3M15 5.3a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4ZM4 16.5h3M11 16.5h9M9 14.3a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4Z',
  guide:
    'M12 6.5C10.3 5.2 8 4.7 4.5 4.8v13c3.5-.1 5.8.4 7.5 1.7 1.7-1.3 4-1.8 7.5-1.7v-13c-3.5-.1-5.8.4-7.5 1.7Zm0 0v13',
  account:
    'M12 12.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4.5 20.5c.6-3.6 3.7-5.5 7.5-5.5s6.9 1.900 7.5 5.500',
  'person-add':
    'M10 12.500a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM3 20.500c.6-3.600 3.500-5.500 7-5.500 1.500 0 2.900.300 4 1M18.500 14v6M15.500 17h6',
  files: 'M14 3H6v18h12V7zM14 3v4h4M12 17v-6M9.500 13.500 12 11l2.500 2.500',
  payslips:
    'M3 6.500h18v11H3zM12 9.500a2.500 2.500 0 1 0 0 5 2.500 2.500 0 0 0 0-5ZM6 12h.1M18 12h.1',
  search: 'M10.500 17a6.500 6.500 0 1 0 0-13 6.500 6.500 0 0 0 0 13ZM15.300 15.300 20 20',
  bell: 'M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5L19 18H5ZM10 20.5h4',
  income: 'M12 19V5.5M6 11.5l6-6 6 6',
  outcome: 'M12 5v13.5M6 12.5l6 6 6-6',
  clock: 'M12 3.7a8.3 8.3 0 1 0 0 16.6 8.3 8.3 0 0 0 0-16.6ZM12 7.5V12l3 2',
  alert: 'M12 4.3 3 19.5h18ZM12 10.3v4M12 16.9v.1',
  clip: 'm8.5 12.5 6-6a2.8 2.8 0 0 1 4 4l-7.7 7.7a4.6 4.6 0 0 1-6.5-6.5L11.5 4.5',
  check: 'm5 12.5 4.5 4.5L19 7.5',
  menu: 'M4 7h16M4 12h16M4 17h16',
  chevron: 'm9.5 6 6 6-6 6',
  close: 'm6 6 12 12M18 6 6 18',
  plus: 'M12 5v14M5 12h14',
  messages: 'M4 5h16v11.500H10.500L6 20v-3.500H4ZM8 9.300h8M8 12.500h5',
  send: 'M4 12 20 4.500 15.500 20 11.500 13.500ZM11.500 13.500 20 4.500',
  reply: 'M9.500 6 4 11.500 9.500 17M4 11.500h10a6 6 0 0 1 6 6',
  more: 'M6 12h.1M12 12h.1M18 12h.1',
  list: 'M9 7h11M9 12h11M9 17h11M4.500 7h.1M4.500 12h.1M4.500 17h.1',
  pin: 'M9 4h6l-.7 6 3.200 3.500h-11L9.700 10ZM12 13.500V20',
  thread: 'M4 5h16v10.500h-8.500L7 19.500v-4H4ZM8 9h8M8 12h5',
  quote: 'M5 5v14M9.500 8h10M9.500 12h10M9.500 16h6',
  poll: 'M6 19v-7M12 19V5M18 19v-10',
  forward: 'M14.5 6 20 11.500 14.500 17M20 11.500H10a6 6 0 0 0-6 6',
  bookmark: 'M7 4h10v16l-5-4-5 4Z',
  copy: 'M9 8.500h10.500V20H9ZM6 15.500H4.500V4H15v1.500',
  muted: 'M6.500 16.500V11a5.500 5.500 0 0 1 9-4.200M17.500 11v7H5M10 20.500h4M4 4l16 16',
  expand: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5',
  panel: 'M4 5h16v14H4ZM14 5v14',
  window: 'M4 8.500h11.500V20H4ZM8.500 8.500V4H20v11.500h-4.500',
  leave: 'M14 4.500H6v15h8M10.500 12H20M16.500 8.500 20 12l-3.500 3.500',
  lock: 'M6 10.500h12V20H6ZM8.500 10.500V8a3.500 3.500 0 0 1 7 0v2.500M12 14v2.500',
  hash: 'M9.500 4 7.500 20M16.500 4l-2 16M4.500 9h15.500M4 15h15.500',
  hidden:
    'M4 4l16 16M9.900 5.700A9.600 9.600 0 0 1 12 5.500c4.500 0 7.600 3.500 9 6.500a13 13 0 0 1-2.700 3.600M6.200 7.800A13 13 0 0 0 3 12c1.400 3 4.500 6.500 9 6.500a9 9 0 0 0 3.800-.8',
  archive: 'M4 5h16v4.500H4ZM5.500 9.500V19h13V9.500M10 13h4',
  people:
    'M9 12a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7ZM2.500 19.500c.5-3.200 3.200-4.900 6.500-4.900s6 1.700 6.500 4.900M15.500 5.300a3.500 3.500 0 0 1 0 6.400M17.500 14.900c2.200.6 3.700 2.200 4 4.600',
  info: 'M12 3.700a8.300 8.300 0 1 0 0 16.600 8.300 8.300 0 0 0 0-16.600ZM12 11.300v4.700M12 8v.1',
  calendar: 'M4.500 6h15v14h-15ZM4.500 10.500h15M8.500 3.700V8M15.500 3.700V8',
  key: 'M8.500 11a4.500 4.500 0 1 0 0 9 4.500 4.500 0 0 0 0-9ZM11.700 12.300 19.500 4.500M16 8l2.700 2.700',
  shield: 'M12 3.500 5 6v5.500c0 4.300 2.900 7.500 7 9 4.100-1.500 7-4.700 7-9V6Z',
  outside: 'M8 16 16.500 7.500M9.500 7.500h7v7',
  write: 'M19.500 12v7.500h-15v-15H12M10 14l1-3 7.500-7.500 2 2L13 13Z',
  star: 'm12 4 2.500 5.200 5.700.8-4.100 4 1 5.700L12 17l-5.100 2.700 1-5.700-4.100-4 5.700-.8Z',
  flag: 'M6 20.500V4.500h11.500l-2.500 4 2.500 4H6',
  camera: 'M4 8.5h3.5L9 6h6l1.5 2.5H20v10.5H4ZM12 10.5a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z',
} as const

export type IconName = keyof typeof PATHS

export default function Icon({ name }: { name: IconName }) {
  return (
    <svg className={`icon icon-${name}`} viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

/** Pictogramme d'un sujet : sa couleur, la même partout (menu, messagerie, réglages), sur un fond
 * très pâle ; pleine quand le sujet est ouvert (`solid`). */
export function Subject({
  name,
  hue = name,
  solid,
}: {
  name: IconName
  hue?: string
  solid?: boolean
}) {
  return (
    <span className={`subject hue-${hue}`} data-solid={solid || undefined}>
      <Icon name={name} />
    </span>
  )
}
