import { FOLDER_NOTE, FOLDER_SAMPLE_CHIP, FOLDER_SAMPLE_INVITE } from './copy.ts'

interface Props {
  /** Fills the chat box with the sample mortgage; null once the folder holds a track. */
  onSampleChip: (() => void) | null
  /** False while a turn runs or the check is archived, which has no input for the chip to fill. */
  live: boolean
}

/** The note that opens a mortgage folder's conversation: where the person pastes their tracks,
 * and, until they do, an invitation to try a sample mortgage first. */
export function FolderNote({ onSampleChip, live }: Props) {
  return (
    <div className="bubble bubble-assistant check-note" role="note">
      <p>{FOLDER_NOTE}</p>
      {onSampleChip !== null && (
        <>
          <p>{FOLDER_SAMPLE_INVITE}</p>
          <div className="chat-samples">
            <button type="button" className="sample-chip" disabled={!live} onClick={onSampleChip}>
              {FOLDER_SAMPLE_CHIP}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
