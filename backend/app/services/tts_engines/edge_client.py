"""The only module that talks to the ``edge_tts`` library (Microsoft Edge's online speech service).

What leaves this computer is exactly what a request needs: the text to speak, the voice name and the rate / pitch /
volume. No project data, file paths, recordings or voice profiles. The library is imported lazily.

This is not an official, guaranteed API. Errors are translated into plain messages; the app does not try to get around
service limits, proxies or workplace network policies.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar
from urllib.request import getproxies, proxy_bypass

from ...core.errors import AppError, Cancelled

T = TypeVar("T")

CONNECT_TIMEOUT_S = 10
RECEIVE_TIMEOUT_S = 30
REQUEST_TIMEOUT_S = 120      # hard limit for one segment
VOICE_LIST_TIMEOUT_S = 15

_BLOCK_HINT = ("Your network or workplace may be blocking this service. The app does not try to get around that. "
               "Try another network, or switch the engine to VoxCPM2 if it is installed.")


class EdgeError(AppError):
    status_code = 502

    def __init__(self, message: str, *, code: str, hint: str | None = None, retriable: bool = False,
                 connection: str | None = None) -> None:
        super().__init__(message, code=code, hint=hint)
        self.retriable = retriable
        self.connection = connection          # "offline" | "service_unavailable" | None (not a connection problem)


# Codes after which the rest of a batch would fail the same way.
NETWORK_CODES = frozenset({"edge_offline", "edge_blocked", "edge_rate_limited", "edge_timeout", "edge_certificate",
                           "edge_service_unavailable", "edge_interrupted"})
STOP_BATCH_CODES = frozenset({"edge_blocked", "edge_certificate"})


SERVICE_HOST = "speech.platform.bing.com"


def system_proxy() -> str | None:
    """The HTTPS proxy this computer is configured to use for the speech service, if any.

    The library would use it for the voice list but not for the speech connection (a ``wss://`` address), which would
    then try to go around the proxy. Both requests follow the computer's network settings instead.
    """
    proxy = getproxies().get("https")
    return None if not proxy or proxy_bypass(SERVICE_HOST) else proxy


def offline_error() -> EdgeError:
    return EdgeError("Could not connect to the Microsoft speech service.", code="edge_offline", retriable=True,
                     hint="Check your internet connection, then try again.", connection="offline")


def translate(exc: BaseException) -> EdgeError:
    """Turn a library / network exception into a message a person can act on."""
    import aiohttp
    from edge_tts import exceptions as ex

    if isinstance(exc, EdgeError):
        return exc
    if isinstance(exc, ex.SkewAdjustmentError):
        # The library answers HTTP 403 by trying to correct for a wrong clock. When that fails, the refusal is the news.
        cause = exc.__cause__ or exc.__context__
        if isinstance(cause, aiohttp.ClientResponseError):
            return translate(cause)
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return EdgeError("The Microsoft speech service did not answer in time.", code="edge_timeout", retriable=True,
                         hint="Try again in a moment.", connection="offline")
    if isinstance(exc, aiohttp.ClientSSLError):          # includes certificate errors; checked before connector errors
        return EdgeError("A secure connection to the speech service could not be verified.", code="edge_certificate",
                         hint="A network that inspects HTTPS traffic can cause this. " + _BLOCK_HINT, connection="offline")
    if isinstance(exc, aiohttp.ClientResponseError):     # HTTP status, including websocket handshake and proxy replies
        if exc.status == 429:
            return EdgeError("The speech service is limiting requests.", code="edge_rate_limited", retriable=True,
                             hint="Wait a few minutes before generating again.", connection="service_unavailable")
        if exc.status in (401, 403, 407, 451):
            return EdgeError(f"The speech service refused the connection (HTTP {exc.status}).", code="edge_blocked",
                             hint=_BLOCK_HINT, connection="service_unavailable")
        return EdgeError(f"The speech service returned an error (HTTP {exc.status}).", code="edge_service_unavailable",
                         retriable=exc.status >= 500, hint="Try again later.", connection="service_unavailable")
    if isinstance(exc, (aiohttp.ClientError, OSError)):
        return offline_error()
    if isinstance(exc, ex.ConnectionClosedBeforeAudio):
        return EdgeError("The speech service closed the connection without sending audio.", code="edge_service_unavailable",
                         retriable=True, hint="This is usually temporary. Try again later or pick another voice.",
                         connection="service_unavailable")
    if isinstance(exc, (ex.IncompleteAudio, ex.WebSocketError)):
        return EdgeError("The connection was interrupted before the audio was complete.", code="edge_interrupted",
                         retriable=True, hint="Try again.", connection="service_unavailable")
    if isinstance(exc, ex.NoAudioReceived):
        return EdgeError("The speech service returned no audio for this text.", code="edge_no_audio",
                         hint="The selected voice may not be able to read it. Try a voice that matches the language.")
    if isinstance(exc, (ex.UnexpectedResponse, ex.UnknownResponse, ex.SkewAdjustmentError)):
        return EdgeError("The speech service answered in a way this app does not understand.", code="edge_service_unavailable",
                         hint="The service may have changed. Check for a newer edge-tts version.",
                         connection="service_unavailable")
    if isinstance(exc, (ValueError, TypeError)):
        return EdgeError("The speech service request was not valid.", code="edge_invalid_voice",
                         hint="Choose the voice again and reset rate, pitch and volume.")
    return EdgeError(f"Speech generation failed ({type(exc).__name__}).", code="edge_service_unavailable",
                     hint="Try again later.", connection="service_unavailable")


def run_cancellable(factory: Callable[[], Awaitable[T]], *, cancelled: Callable[[], bool] | None, timeout_s: float) -> T:
    """Run one network call from a worker thread, giving up quickly when the job is cancelled."""

    async def main() -> T:
        task = asyncio.ensure_future(factory())
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s
        while not task.done():
            stop = cancelled is not None and cancelled()
            if stop or loop.time() >= deadline:
                task.cancel()
                with contextlib.suppress(BaseException):
                    await task
                if stop:
                    raise Cancelled()
                raise asyncio.TimeoutError
            await asyncio.wait({task}, timeout=0.2)
        return task.result()

    return asyncio.run(main())


class EdgeClient:
    """Real network client. Tests replace it with a double whose output is labelled synthetic."""

    synthetic = False

    def installed(self) -> bool:
        return importlib.util.find_spec("edge_tts") is not None

    def version(self) -> str | None:
        try:
            from importlib.metadata import version

            return version("edge-tts")
        except Exception:  # noqa: BLE001
            return None

    def _require(self) -> None:
        if not self.installed():
            raise EdgeError("The edge-tts library is not installed.", code="edge_deps_missing",
                            hint="Run ./start.sh --lite (or ./start.sh --setup), then restart the app.")

    def list_voices(self) -> list[dict[str, Any]]:
        self._require()
        try:
            import edge_tts

            proxy = system_proxy()
            return list(run_cancellable(lambda: edge_tts.list_voices(proxy=proxy), cancelled=None,
                                        timeout_s=VOICE_LIST_TIMEOUT_S))
        except Exception as exc:  # noqa: BLE001 - every failure is translated, never swallowed
            raise translate(exc) from exc

    def synthesize(self, text: str, *, voice: str, rate: int, pitch: int, volume: int,
                   cancelled: Callable[[], bool] | None = None) -> bytes:
        """One attempt. Returns the service's MP3 bytes, complete or not at all."""
        self._require()
        try:
            import edge_tts

            async def collect() -> bytes:
                communicate = edge_tts.Communicate(
                    text, voice, rate=f"{rate:+d}%", pitch=f"{pitch:+d}Hz", volume=f"{volume:+d}%",
                    connect_timeout=CONNECT_TIMEOUT_S, receive_timeout=RECEIVE_TIMEOUT_S, proxy=system_proxy(),
                    max_retries=0)                 # retries are bounded and cancellable in one place: the engine
                chunks: list[bytes] = []
                async for message in communicate.stream():
                    if message["type"] == "audio":
                        chunks.append(message["data"])
                return b"".join(chunks)

            data = run_cancellable(collect, cancelled=cancelled, timeout_s=REQUEST_TIMEOUT_S)
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            raise translate(exc) from exc
        if not data:
            raise EdgeError("The speech service returned no audio.", code="edge_no_audio",
                            hint="Try a voice that matches the language of the text.")
        return data
