import { DEMO_PATH, INVITE_MESSAGE } from './copy.ts'

/** The wa.me composer with the invite filled in, leaving only the pick of a contact or group.
 * An empty line separates the three paragraphs: the pitch, then the page's address and the
 * demo's, each right under the line that leads into it, so a reader who wants the demo taps
 * straight into it. Both addresses are of whichever deployment sent the invite. */
export function whatsAppInviteUrl(): string {
  const { origin } = window.location
  const message =
    `${INVITE_MESSAGE.pitch}\n\n${INVITE_MESSAGE.site}\n${origin}\n\n` +
    `${INVITE_MESSAGE.demo}\n${origin}${DEMO_PATH}`
  return `https://wa.me/?text=${encodeURIComponent(message)}`
}
