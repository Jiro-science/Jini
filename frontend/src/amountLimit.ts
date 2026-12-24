// Un nombre trop long ne tient ni dans la base ni dans un calcul exact du navigateur. Limite
// technique, pas un plafond d'entreprise : quinze chiffres, soit près d'un million de milliards.
const MAX_DIGITS = 15
const NUMBERS = '.amount-field input, input[inputmode="numeric"], input[inputmode="decimal"]'

/** Sur tous les champs de nombre de Jini : le navigateur refuse l'envoi et dit pourquoi. La
 * touche Entrée clique aussi le bouton d'envoi : tout envoi passe donc par ce contrôle. */
export function limitAmounts(root: Document): void {
  root.addEventListener(
    'click',
    () => {
      for (const field of root.querySelectorAll<HTMLInputElement>(NUMBERS)) {
        const whole = field.value.split(/[.,]/)[0]?.replace(/\D/g, '') ?? ''
        field.setCustomValidity(
          whole.length > MAX_DIGITS ? `Nombre trop grand : ${MAX_DIGITS} chiffres au plus.` : '',
        )
      }
    },
    true,
  )
}
