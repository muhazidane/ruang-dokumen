"""Fail-fast process-local admission; no waiting queue or background jobs."""
from threading import BoundedSemaphore

BUSY_MESSAGE = "Layanan sedang sibuk. Silakan coba lagi sebentar."


class ChatCapacity:
    def __init__(self, maximum):
        self.slots = BoundedSemaphore(maximum)

    def acquire(self):
        return self.slots.acquire(blocking=False)

    def release(self):
        self.slots.release()
