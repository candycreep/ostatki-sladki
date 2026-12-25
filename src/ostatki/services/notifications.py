"""The event carries the booking snapshot. Resolve only the address at delivery time."""

from dataclasses import dataclass
from datetime import datetime

from ostatki.domain.access.model import AccountId
from ostatki.domain.events import CREATED, WITHDRAWN, Event
from ostatki.ports.access import Accounts
from ostatki.ports.events import PermanentFailure


@dataclass(frozen=True, slots=True)
class Notice:
    recipient: str
    subject: str
    text: str


async def prepare_notice(event: Event, accounts: Accounts) -> Notice:
    details = event.payload
    if details.get("booking_id") != event.subject_id or not details.get("buyer_id"):
        raise PermanentFailure("invalid_booking")
    buyer = await accounts.get(AccountId(details["buyer_id"]))
    if buyer is None:
        raise PermanentFailure("recipient_missing")
    if event.kind == CREATED:
        end = datetime.fromisoformat(details["pickup_ends_at"]).strftime("%d.%m.%Y %H:%M")
        return Notice(
            str(buyer.email), "Бронь создана", f"Бронь {event.subject_id}. Выдача до {end}."
        )
    if event.kind != WITHDRAWN or not details.get("reason") or not details.get("withdrawn_by"):
        raise PermanentFailure("withdrawal_missing")
    return Notice(
        str(buyer.email),
        "Пекарня отменила бронь",
        f"Бронь {event.subject_id}. Причина: {details['reason']}",
    )
