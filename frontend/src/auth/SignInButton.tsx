import { useState } from 'react'
import type { ReactNode } from 'react'
import { getAuthConfig } from '../api/auth.ts'
import { errorText } from '../api/client.ts'
import { SIGN_IN } from '../copy.ts'
import { startGoogleSignIn } from './googleRedirect.ts'
import { SignInReasons } from './SignInReasons.tsx'

/**
 * The landing's sign-in button: asks the server for the Google client id and leaves for Google.
 * Under the button it shows why a sign-in failed, whether Google refused it or the client id
 * could not be fetched, and then the toggle that explains signing in with Google, with beside
 * on the toggle's line. While the explanation is open, the whole area is framed as one panel, so
 * the text about Google reads apart from the pitch about the analyzer above it.
 */
export function SignInButton({ refusal, beside }: { refusal?: string; beside?: ReactNode }) {
  const [error, setError] = useState<string | null>(null)
  const [explained, setExplained] = useState(false)
  const start = () =>
    getAuthConfig().then(
      ({ clientId }) => startGoogleSignIn(clientId),
      (e: unknown) => setError(errorText(e)),
    )
  const message = error ?? refusal
  return (
    <div className={explained ? 'sign-in sign-in-open' : 'sign-in'}>
      <button type="button" className="sign-in-button" onClick={start}>
        <span className="sign-in-mark" aria-hidden="true">G</span>
        {SIGN_IN}
      </button>
      {message !== undefined && <p role="alert" className="error">{message}</p>}
      <SignInReasons open={explained} onOpenChange={setExplained} beside={beside} />
    </div>
  )
}
