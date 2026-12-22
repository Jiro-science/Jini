const SIDE = 480

/** Recadre au carré et réencode en JPEG léger : les métadonnées de l'appareil (lieu, modèle) ne
 * sortent jamais du téléphone. `top` : part de l'espace en trop laissée au-dessus. */
export async function square(file: File, top = 1 / 3): Promise<File> {
  const image = await createImageBitmap(file)
  const side = Math.min(image.width, image.height)
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIDE
  const context = canvas.getContext('2d')
  if (!context) throw new Error('canvas')
  // Un PNG transparent : sur fond blanc, pas noir.
  context.fillStyle = '#fff'
  context.fillRect(0, 0, SIDE, SIDE)
  const [x, y] = [(image.width - side) / 2, (image.height - side) * top]
  context.drawImage(image, x, y, side, side, 0, 0, SIDE, SIDE)
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/jpeg', 0.85))
  if (!blob) throw new Error('jpeg')
  return new File([blob], 'photo.jpg', { type: 'image/jpeg' })
}
