import './index.css'
import './controls.css'
import './dialog.css'
import './forms.css'
import './people.css'
import './messaging.css'
import { readPage } from './preload'

// Tout part en même temps : l'application, le code de la page demandée et ses données. L'un après
// l'autre, un téléphone attendrait trois allers-retours.
void readPage(location.pathname)
void import('./pages').then(({ readyCode }) => readyCode(location.pathname))
void import('./start')
