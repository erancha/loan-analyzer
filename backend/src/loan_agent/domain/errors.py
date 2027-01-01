"""Domain errors; finances and loan errors carry a person-readable message naming the field."""

from datetime import datetime


class FinancesError(ValueError):
    """A finances update or read broke the finances contract."""


class LoanError(ValueError):
    """A loan request has an amount outside its legal range."""


class CheckNotFoundError(Exception):
    """The check does not exist for this person."""


class AwaitingOfferNotFoundError(Exception):
    """The check holds no awaiting offer of this id."""

    def __init__(self, check_id: str, awaiting_id: str) -> None:
        super().__init__(f"check {check_id!r} holds no awaiting offer {awaiting_id!r}")
        self.check_id = check_id
        self.awaiting_id = awaiting_id


class NoTakenLoanError(Exception):
    """The check holds no report of a taken loan, or none that awaits confirmation."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id!r} holds no such report of a taken loan")
        self.check_id = check_id


class TurnConflictError(Exception):
    """A turn is already running for the check."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id!r} is still answering")
        self.check_id = check_id


class CheckArchivedError(Exception):
    """The check is archived; it takes no more messages."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id!r} is archived")
        self.check_id = check_id


class CheckNotFreshError(Exception):
    """The check is no longer new, so it cannot become a folder or a rolling check, nor a rolling
    check a loan's: it already is of one kind, or, for a folder or a plan built in the chat, holds
    a message of the person's."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id!r} is already under way")
        self.check_id = check_id


class NotOnRollingCheckError(Exception):
    """What was asked for is not for a rolling check: its loans run for the plan's years, so it
    has no term card, and it is not cloned."""

    def __init__(self, check_id: str) -> None:
        super().__init__(
            f"check {check_id!r} is a rolling check, which takes its term from its plan and is "
            "not cloned"
        )
        self.check_id = check_id


class NotAdminError(Exception):
    """The person is not an admin, and asked for what only an admin may do."""


class PlanNeedsEmptyFolderError(Exception):
    """A mortgage is planned only in a mortgage folder that holds no track."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id!r} is not a mortgage folder with no tracks")
        self.check_id = check_id


class TakenLoanEndedError(Exception):
    """Every payment of the check's taken loan fell due, so its report stands."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"the taken loan of check {check_id!r} ended and stays reported")
        self.check_id = check_id


class FolderHoldsNoLoanError(Exception):
    """The check is a mortgage folder, which never holds a loan."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id!r} is a mortgage folder and holds no loan")
        self.check_id = check_id


class TrackChangesInFolderError(Exception):
    """The check is a track of a mortgage, whose term, ceiling and offers change in its folder
    alone, where each change is held against the whole mortgage's ceiling."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id!r} is a mortgage track and changes in its folder")
        self.check_id = check_id


class CheckNotRestorableError(Exception):
    """The check is not archived."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id!r} cannot be restored")
        self.check_id = check_id


class TurnLimitError(Exception):
    """The person used all the messages allowed across their checks within a rolling time window."""

    def __init__(self, limit: int, next_allowed: datetime) -> None:
        super().__init__(
            f"Message limit of {limit} reached; the next message is allowed at "
            f"{next_allowed.isoformat()}"
        )
        self.limit = limit
        self.next_allowed = next_allowed


class InvalidTokenError(Exception):
    """An ID token failed verification; the message says why, for the person."""


class UnreadablePdfError(Exception):
    """An uploaded file holds no text to read. reason is not_pdf, protected (it opens only with
    a password), no_text (its pages are pictures, as a scan's are) or too_long."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class StatementNeedsEmptyCheckError(Exception):
    """A mortgage's statement was sent to a check a mortgage cannot start in: one that holds a
    loan, a message or a track."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id} cannot start a mortgage")
        self.check_id = check_id


class StatementNotReadError(Exception):
    """A confirmation came for a check that holds no read statement."""

    def __init__(self, check_id: str) -> None:
        super().__init__(f"check {check_id} holds no read statement")
        self.check_id = check_id
