"""Outbox topic -> handler registry.

Empty in phase 1: no external side effects exist yet. WhatsApp (after the BSP is
confirmed), notifications and dashboard refreshes register handlers here.
A message whose topic has no handler is retried with backoff and then
dead-lettered for human review — it is never silently dropped.
"""

from __future__ import annotations

from gbo_api.shared.outbox import Handler

HANDLERS: dict[str, Handler] = {}
