"""Send-only Hermes delivery platform for Home Activity."""
import asyncio
import datetime
import os
import re

from gateway.config import Platform
from gateway.platforms.base import BasePlatformAdapter, SendResult
from .transport import DEFAULT_URL, post


CRON_WRAPPER = re.compile(r"\ACronjob Response: [\s\S]*?\n\(job_id: [^\n]*\)\n-------------\n\n")
CRON_FOOTER = re.compile(r"\n\nTo stop or manage this job, send me a new message \(e\.g\. \"stop reminder [^\n]*\"\)\.\Z")


def unwrap(text):
    """Drop the header and footer cron wraps around a delivered body (cron.wrap_response);
    Activity shows the job name itself and has its own controls."""
    if not CRON_WRAPPER.match(text):
        return text
    return CRON_FOOTER.sub("", CRON_WRAPPER.sub("", text, count=1), count=1)


def is_failure_notice(text):
    """Recognize Hermes' cron failure notice prefixes only."""
    return bool(re.match(r"\A⚠️ Cron '[\s\S]*?' (?:failed\b|ran, but\b)", unwrap(text)))


def register(ctx):
    def payload(text, metadata=None):
        execution = ctx.current_cron_execution()
        job_id = getattr(execution, "job_id", None) if execution else (metadata or {}).get("job_id")
        cron = bool(execution or job_id)
        return {
            "source": "cron" if cron else "message",
            "profile": getattr(execution, "profile", None),
            "job_id": job_id,
            "job_name": getattr(execution, "job_name", None),
            # Delivery time, not start time: cron names the run's output file when the run ends,
            # and Home pairs a delivery with that file within two minutes.
            "run_at": datetime.datetime.now().astimezone().isoformat() if cron else None,
            "failure": is_failure_notice(text),
            "text": unwrap(text) if cron else text,
        }

    async def deliver(text, metadata=None):
        data = payload(text, metadata)
        url = os.environ.get("SITES_DELIVERY_URL") or DEFAULT_URL
        return await asyncio.to_thread(post, data, url)

    class SitesAdapter(BasePlatformAdapter):
        # Activity truncates the serialized request; avoid gateway pre-chunking.
        MAX_MESSAGE_LENGTH = 2**63 - 1

        def __init__(self, config):
            super().__init__(config, Platform("sites"))

        async def connect(self, *, is_reconnect=False):
            self._mark_connected()
            return True

        async def disconnect(self):
            self._mark_disconnected()

        async def send(self, chat_id, content, reply_to=None, metadata=None):
            message_id = await deliver(content, metadata)
            return SendResult(success=True, message_id=message_id)

        async def get_chat_info(self, chat_id):
            return {"name": "Home Activity", "type": "channel"}

    async def standalone_sender(pconfig, chat_id, message, *, thread_id=None,
                                media_files=None, force_document=False):
        if media_files:
            return {"error": "sites delivery does not support attachments"}
        message_id = await deliver(message)
        return {"success": True, "message_id": message_id, "platform": "sites", "chat_id": chat_id}

    ctx.register_platform(
        name="sites", label="Home Activity", adapter_factory=SitesAdapter,
        check_fn=lambda: True, validate_config=lambda config: True,
        is_connected=lambda config: True, config_connected_fn=lambda config: True,
        env_enablement_fn=lambda: {"home_channel": {"chat_id": "activity", "name": "Home Activity"}},
        cron_deliver_env_var="SITES_HOME_CHANNEL", standalone_sender_fn=standalone_sender,
        max_message_length=0,
    )
