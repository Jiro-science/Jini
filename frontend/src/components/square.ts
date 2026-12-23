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
  const bytes = imageOnly(new Uint8Array(await blob.arrayBuffer()))
  return new File([bytes], 'photo.jpg', { type: 'image/jpeg' })
}

/** Certains navigateurs ajoutent leurs blocs (Exif, couleurs) au JPEG qu'ils produisent. Le serveur
 * n'accepte que l'image : on les retire. */
export function imageOnly(jpeg: Uint8Array<ArrayBuffer>): Uint8Array<ArrayBuffer> {
  const kept = [jpeg.subarray(0, 2)]
  let at = 2
  const byte = (index: number) => jpeg[index] ?? 0
  while (at + 4 <= jpeg.length && byte(at) === 0xff && byte(at + 1) !== 0xda) {
    const marker = byte(at + 1)
    const end = at + 2 + byte(at + 2) * 256 + byte(at + 3)
    // E1 à EF : blocs d'application ; FE : commentaire. E0 est l'en-tête JFIF.
    if (!((marker > 0xe0 && marker <= 0xef) || marker === 0xfe)) kept.push(jpeg.subarray(at, end))
    at = end
  }
  kept.push(jpeg.subarray(at))
  const out = new Uint8Array(kept.reduce((size, part) => size + part.length, 0))
  let position = 0
  for (const part of kept) {
    out.set(part, position)
    position += part.length
  }
  return out
}
