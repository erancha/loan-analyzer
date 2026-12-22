import { DEMO_PATH, INVITE_MESSAGE } from './copy.ts'

/** The wa.me composer with the invite filled in, leaving only the pick of a contact or group.
 * An empty line separates the three paragraphs: the pitch, then the demo's address and the
 * page's, each right under the line that leads into it. The demo comes first because it shows the
 * analyzer's worth before a reader is asked to sign in; WhatsApp builds its preview from the first
 * address, so the preview shows the demo. Both addresses are of whichever deployment sent the
 * invite. */
export function whatsAppInviteUrl(): string {
  const { origin } = window.location
  const message =
    `${INVITE_MESSAGE.pitch}\n\n${INVITE_MESSAGE.demo}\n${origin}${DEMO_PATH}\n\n` +
    `${INVITE_MESSAGE.site}\n${origin}`
  return `https://wa.me/?text=${encodeURIComponent(message)}`
}
