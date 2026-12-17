from collections import OrderedDict
from math import ceil
from time import monotonic

from fastapi import HTTPException, Request


class AuthRateLimiter:
    window_seconds = 60
    max_clients = 2048

    def __init__(self):
        self.windows: OrderedDict[tuple[str, str], tuple[float, int]] = OrderedDict()

    def check(self, operation: str, host: str, limit: int) -> None:
        # Called from an async dependency without yielding while updating the window.
        now = monotonic()
        while self.windows and next(iter(self.windows.values()))[0] <= now:
            self.windows.popitem(last=False)

        key = (operation, host)
        if key in self.windows:
            expires, count = self.windows[key]
        elif len(self.windows) < self.max_clients:
            expires, count = now + self.window_seconds, 0
        else:
            expires, _ = next(iter(self.windows.values()))
            count = limit

        if count >= limit:
            raise HTTPException(
                status_code=429, detail="Too many sign-in or registration attempts. Try again shortly.",
                headers={"Retry-After": str(max(1, ceil(expires - now)))},
            )
        self.windows[key] = (expires, count + 1)


async def limit_login(request: Request) -> None:
    request.state.auth_limiter.check("login", request.client.host if request.client else "unknown", 12)


async def limit_registration(request: Request) -> None:
    request.state.auth_limiter.check("register", request.client.host if request.client else "unknown", 8)


async def limit_otp_send(request: Request) -> None:
    request.state.auth_limiter.check("otp_send", request.client.host if request.client else "unknown", 10)


async def limit_otp_verify(request: Request) -> None:
    request.state.auth_limiter.check("otp_verify", request.client.host if request.client else "unknown", 20)
