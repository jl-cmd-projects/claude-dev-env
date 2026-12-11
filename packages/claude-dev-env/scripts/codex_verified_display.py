"""Check assistant messages before the Codex terminal receives them."""

from __future__ import annotations

import asyncio
import hmac
import json
import os
import secrets
import shutil
import sys
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from pathlib import Path

STOP_GATE = Path(__file__).resolve().parent.parent / "hooks" / "blocking" / "final_reply_gate.py"
TOKEN_ENV = "CDE_DISPLAY_TOKEN"
STREAM_METHODS = frozenset({
    "item/agentMessage/delta", "rawResponseItem/completed", "rawResponse/completed",
})
WITHHELD = "Reply withheld. The verification check needs attention."
MAX_PROTOCOL_BYTES = 16 * 1024 * 1024
CHECK_TIMEOUT_SECONDS = 37


class ReplyFilter:
    """Drop draft deltas and check completed assistant text before forwarding it."""

    def __init__(self, verify: Callable[[str], Awaitable[bool]]) -> None:
        self.verify = verify

    async def forward(self, packet: dict) -> dict | None:
        """Filter the next app-server packet, leaving other events intact."""
        method = packet.get("method")
        if method in STREAM_METHODS:
            return None
        if method == "item/started":
            item = packet["params"]["item"]
            if item.get("type") == "agentMessage":
                item["text"] = ""
        await self._review(packet)
        return packet

    async def _review(self, value: object) -> None:
        if isinstance(value, list):
            for item in value:
                await self._review(item)
        elif isinstance(value, dict):
            if value.get("type") == "agentMessage" and (text := value["text"]).strip():
                if not await self.verify(text):
                    value["text"] = WITHHELD
            else:
                for item in value.values():
                    await self._review(item)


async def check(workspace: Path, text: str) -> bool:
    """Check text in the workspace without exposing it on the terminal."""
    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable, str(STOP_GATE), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return False
    try:
        payload = json.dumps({"last_assistant_message": text, "cwd": str(workspace)}).encode()
        await asyncio.wait_for(process.communicate(payload), CHECK_TIMEOUT_SECONDS)
        return process.returncode == 0
    except TimeoutError:
        return False
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def launch(workspace: Path) -> int:
    """Run a single stock Codex terminal over an authenticated local connection."""
    from websockets.asyncio.server import serve

    executable = shutil.which(os.environ.get("CDE_CODEX_EXECUTABLE", "codex"))
    if executable is None:
        raise OSError("The Codex launcher is missing.")
    token = secrets.token_urlsafe(32)
    connected = False

    def authenticate(connection, request):
        headers = request.headers.get_all("Authorization")
        if len(headers) != 1 or not hmac.compare_digest(headers[0], f"Bearer {token}"):
            return connection.respond(HTTPStatus.UNAUTHORIZED, "Authentication required.\n")
        if connected:
            return connection.respond(HTTPStatus.CONFLICT, "A client is connected.\n")
        return None

    async def proxy(socket):
        nonlocal connected
        if connected:
            await socket.close(code=1013)
            return
        connected = True
        try:
            await relay(socket, executable, workspace)
        finally:
            connected = False

    async with serve(proxy, "127.0.0.1", 0, origins=[None], process_request=authenticate) as listener:
        port = listener.sockets[0].getsockname()[1]
        terminal = await asyncio.create_subprocess_exec(
            executable, "--remote", f"ws://127.0.0.1:{port}",
            "--remote-auth-token-env", TOKEN_ENV,
            cwd=workspace, env={**os.environ, TOKEN_ENV: token},
        )
        try:
            return await terminal.wait()
        finally:
            if terminal.returncode is None:
                terminal.terminate()
                await terminal.wait()


async def relay(socket, executable: str, workspace: Path) -> None:
    """Forward requests and check server output before sending it to the terminal."""
    server = await asyncio.create_subprocess_exec(
        executable, "app-server", "--stdio", cwd=workspace,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        limit=MAX_PROTOCOL_BYTES,
    )
    reader, writer = server.stdout, server.stdin
    assert reader is not None and writer is not None
    reply_filter = ReplyFilter(lambda text: check(workspace, text))

    async def requests() -> None:
        async for message in socket:
            if not isinstance(message, str) or "\r" in message or "\n" in message:
                await socket.close(code=1003)
                return
            packet = json.loads(message)
            params = packet.get("params")
            if isinstance(params, dict) and params.get("cwd") and Path(params["cwd"]).resolve() != workspace:
                await socket.close(code=1008, reason="The verified session uses one workspace.")
                return
            writer.write(message.encode() + b"\n")
            await writer.drain()

    async def responses() -> None:
        async for line in reader:
            packet = await reply_filter.forward(json.loads(line))
            if packet is not None:
                await socket.send(json.dumps(packet))

    tasks = [asyncio.create_task(requests()), asyncio.create_task(responses())]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if server.returncode is None:
            server.terminate()
            await server.wait()


def main() -> int:
    """Start Codex in the current directory with reply checks at display time."""
    if len(sys.argv) != 1:
        print("Start the terminal without arguments, then type your prompt.", file=sys.stderr)
        return 2
    try:
        return asyncio.run(launch(Path.cwd().resolve()))
    except ImportError:
        print("Install Python websockets 14 or newer to start verified Codex.", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"Verified Codex could not start: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
