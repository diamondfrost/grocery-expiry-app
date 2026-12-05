import asyncio
from datetime import date
from email.message import EmailMessage
import logging
import os
import smtplib
from sqlalchemy.orm import Session

from .models import AppSettings, GroceryItem, NotificationLog

logger = logging.getLogger(__name__)


def get_or_create_settings(db: Session) -> AppSettings:
    settings = db.query(AppSettings).filter(AppSettings.id == 1).first()
    if not settings:
        settings = AppSettings(
            id=1,
            reminder_days_before=3,
            browser_notifications_enabled=True,
            email_notifications_enabled=False,
            smtp_port=587,
            smtp_use_tls=True,
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


def compute_expiry_metadata(item: GroceryItem, reminder_days: int = 3) -> tuple[Optional_int := int | None, str]:
    if item.does_not_expire or item.expiry_date is None:
        return None, "non_expiring"
    days_left = (item.expiry_date - date.today()).days
    if days_left < 0:
        return days_left, "expired"
    if days_left == 0:
        return days_left, "expires_today"
    if days_left <= reminder_days:
        return days_left, "expiring_soon"
    return days_left, "fresh"


def send_smtp_email_sync(
    settings: AppSettings,
    subject: str,
    body_text: str,
) -> tuple[bool, str]:
    host = (settings.smtp_host or os.environ.get("SMTP_HOST") or "").strip()
    port = settings.smtp_port or int(os.environ.get("SMTP_PORT", "587"))
    username = (settings.smtp_username or os.environ.get("SMTP_USERNAME") or "").strip()
    password = (settings.smtp_password or os.environ.get("SMTP_PASSWORD") or "").strip()
    recipient = (settings.recipient_email or os.environ.get("ALERT_RECIPIENT_EMAIL") or "").strip()

    if not host or not recipient:
        return False, "SMTP host and recipient email are required."

    sender = username if "@" in username else f"freshkeep@{host}"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body_text)

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=10) as server:
                if username and password:
                    server.login(username, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=10) as server:
                server.ehlo()
                if settings.smtp_use_tls:
                    server.starttls()
                    server.ehlo()
                if username and password:
                    server.login(username, password)
                server.send_message(msg)
        return True, "Email sent successfully."
    except Exception as exc:
        logger.warning("SMTP send failed: %s", exc)
        return False, str(exc)


async def evaluate_expiry_reminders(db: Session) -> list[NotificationLog]:
    """Scan active inventory, generate new in-app alerts, and dispatch optional email digest."""
    settings = get_or_create_settings(db)
    reminder_days = settings.reminder_days_before

    active_items = (
        db.query(GroceryItem)
        .filter(
            GroceryItem.is_consumed.is_(False),
            GroceryItem.does_not_expire.is_(False),
            GroceryItem.expiry_date.is_not(None),
        )
        .all()
    )

    newly_created: list[NotificationLog] = []
    today = date.today()

    for item in active_items:
        assert item.expiry_date is not None
        days_left = (item.expiry_date - today).days
        brand_prefix = f"{item.brand} " if item.brand else ""
        display_name = f"{brand_prefix}{item.name}".strip()

        alert_type: str | None = None
        title = ""
        message = ""

        if days_left < 0:
            alert_type = "expired"
            overdue = abs(days_left)
            day_word = "day" if overdue == 1 else "days"
            title = f"Expired: {display_name}"
            message = (
                f"{display_name} expired {overdue} {day_word} ago "
                f"({item.expiry_date.isoformat()}). Check before consuming or discard."
            )
        elif days_left == 0:
            alert_type = "expires_today"
            title = f"Expires Today: {display_name}"
            message = f"{display_name} ({item.storage_location}) expires today ({item.expiry_date.isoformat()})!"
        elif days_left <= reminder_days:
            alert_type = "expiring_soon"
            day_word = "day" if days_left == 1 else "days"
            title = f"Expiring in {days_left} {day_word}: {display_name}"
            message = (
                f"{display_name} in your {item.storage_location} will expire on "
                f"{item.expiry_date.isoformat()} ({days_left} {day_word} left)."
            )

        if not alert_type:
            continue

        dedupe_key = f"{item.id}:{alert_type}:{item.expiry_date.isoformat()}"
        exists = (
            db.query(NotificationLog)
            .filter(NotificationLog.dedupe_key == dedupe_key)
            .first()
        )
        if not exists:
            notif = NotificationLog(
                item_id=item.id,
                dedupe_key=dedupe_key,
                alert_type=alert_type,
                title=title,
                message=message,
                is_read=False,
                emailed=False,
            )
            db.add(notif)
            newly_created.append(notif)

    if newly_created:
        db.commit()
        for n in newly_created:
            db.refresh(n)

        if settings.email_notifications_enabled and settings.recipient_email and settings.smtp_host:
            lines = [
                "Hello from FreshKeep Grocery Tracker,",
                "",
                "The following grocery items need your attention:",
                "",
            ]
            for n in newly_created:
                lines.append(f"• {n.title} — {n.message}")
            lines.extend(["", "Open FreshKeep to mark items consumed or update their dates."])
            subject = f"FreshKeep Alert: {len(newly_created)} grocery item(s) expiring soon"
            ok, _ = await asyncio.to_thread(
                send_smtp_email_sync, settings, subject, "\n".join(lines)
            )
            if ok:
                for n in newly_created:
                    n.emailed = True
                db.commit()

    return newly_created
