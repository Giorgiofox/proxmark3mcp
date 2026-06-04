"""Proxmark3 MCP server.

Exposes the Proxmark3 `pm3` client to an MCP host (e.g. Claude) as a set of
tools. Each tool call runs the pm3 client one-shot (`pm3 -c "<command>"`),
which connects, executes, and disconnects. Device access is serialized with an
asyncio lock because a Proxmark3 only allows one client at a time.

Design: hybrid. A generic `pm3_exec` passthrough for the full command surface
plus a handful of curated, typed tools for the most common operations.

Configuration (environment variables):
  PM3_BIN           Path to the pm3 wrapper. Default: "pm3" (resolved on PATH).
                    Point this at a specific build if your client must match the
                    firmware version flashed on the device.
  PM3_DEFAULT_PORT  Default serial port (e.g. /dev/cu.usbmodemiceman1). If unset,
                    pm3 auto-detects the first device.
  PM3_TIMEOUT       Default per-command timeout in seconds (default 60).
"""

from __future__ import annotations

import asyncio
import os
import shlex
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

PM3_BIN = os.environ.get("PM3_BIN", "pm3")
PM3_DEFAULT_PORT = os.environ.get("PM3_DEFAULT_PORT") or None
DEFAULT_TIMEOUT = int(os.environ.get("PM3_TIMEOUT", "60"))

mcp = FastMCP(
    "proxmark3",
    instructions=(
        "Drive a Proxmark3 RFID research device via its `pm3` client.\n\n"
        "Use `pm3_list_devices` first to see connected hardware. Target a "
        "specific device with the `port` (e.g. /dev/cu.usbmodemiceman1) or "
        "`index` argument when more than one is attached.\n\n"
        "`pm3_exec` runs any pm3 command (e.g. 'hf mf autopwn', 'lf hid read'). "
        "Curated helpers (hw_status, hf_search, lf_search, mf_info) wrap common "
        "ones. pm3 command syntax: a space-separated path then flags, e.g. "
        "'hf 14a info', 'lf search', 'hf mf dump'. Add '-h' to any command for "
        "its built-in help.\n\n"
        "Only one client can talk to a device at a time; calls are serialized."
    ),
)

# Proxmark3 allows a single client connection at a time.
_device_lock = asyncio.Lock()


def _build_argv(command: str, port: str | None, index: int | None) -> list[str]:
    argv: list[str] = [PM3_BIN]
    if index is not None:
        argv += ["-n", str(index)]
    elif port or PM3_DEFAULT_PORT:
        argv += ["-p", port or PM3_DEFAULT_PORT]  # type: ignore[list-item]
    argv += ["-c", command]
    return argv


async def _run_pm3(
    command: str,
    port: str | None = None,
    index: int | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> str:
    """Run one pm3 command and return combined stdout/stderr."""
    argv = _build_argv(command, port, index)
    async with _device_lock:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return (
                f"[TIMEOUT after {timeout}s] command: {command}\n"
                "Device may be disconnected, busy, or the command needs longer. "
                "Increase `timeout` or check `pm3_list_devices`."
            )
    text = out.decode("utf-8", errors="replace").rstrip()
    return text or "[no output]"


def _trim_session_noise(text: str) -> str:
    """Drop the boilerplate session/banner lines pm3 prints on every connect."""
    drop_prefixes = (
        "[=] Session log",
        "[+] loaded `",
        "[+] execute command from commandline:",
        "[+] Using UART port",
        "[+] Communicating with PM3 over",
    )
    lines = [ln for ln in text.splitlines() if not ln.startswith(drop_prefixes)]
    return "\n".join(lines).strip() or text


# --------------------------------------------------------------------------- #
# Generic passthrough
# --------------------------------------------------------------------------- #
@mcp.tool()
async def pm3_exec(
    command: Annotated[
        str,
        Field(description="Full pm3 command, e.g. 'hf mf autopwn' or 'lf search'."),
    ],
    port: Annotated[
        str | None,
        Field(description="Serial port to target, e.g. /dev/cu.usbmodemiceman1."),
    ] = None,
    index: Annotated[
        int | None,
        Field(description="1-based device index from pm3_list_devices."),
    ] = None,
    timeout: Annotated[
        int, Field(description="Timeout in seconds.", ge=1, le=900)
    ] = DEFAULT_TIMEOUT,
) -> str:
    """Run an arbitrary pm3 client command and return its output.

    This is the full command surface. The command string is passed verbatim to
    `pm3 -c`; it is NOT run through a shell, so no shell injection is possible.
    Add '-h' to a command (e.g. 'hf mf -h') to discover subcommands and flags.
    """
    return _trim_session_noise(await _run_pm3(command, port, index, timeout))


# --------------------------------------------------------------------------- #
# Curated helpers
# --------------------------------------------------------------------------- #
@mcp.tool()
async def pm3_list_devices() -> str:
    """List connected Proxmark3 devices and their serial ports (`pm3 --list`)."""
    async with _device_lock:
        proc = await asyncio.create_subprocess_exec(
            PM3_BIN,
            "--list",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=15)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return "[TIMEOUT] could not list devices"
    return out.decode("utf-8", errors="replace").strip() or "[no devices found]"


@mcp.tool()
async def hw_status(
    port: str | None = None, index: int | None = None
) -> str:
    """Show device hardware status: voltages, antenna, temperature, mode."""
    return _trim_session_noise(await _run_pm3("hw status", port, index))


@mcp.tool()
async def hw_version(
    port: str | None = None, index: int | None = None
) -> str:
    """Show firmware/bootrom/FPGA versions and chip info."""
    return _trim_session_noise(await _run_pm3("hw version", port, index))


@mcp.tool()
async def hf_search(
    port: str | None = None,
    index: int | None = None,
    timeout: Annotated[int, Field(ge=1, le=300)] = 90,
) -> str:
    """Search for any High-Frequency (13.56 MHz) tag in the field (`hf search`)."""
    return _trim_session_noise(await _run_pm3("hf search", port, index, timeout))


@mcp.tool()
async def lf_search(
    port: str | None = None,
    index: int | None = None,
    timeout: Annotated[int, Field(ge=1, le=300)] = 90,
) -> str:
    """Search for any Low-Frequency (125/134 kHz) tag in the field (`lf search`)."""
    return _trim_session_noise(await _run_pm3("lf search", port, index, timeout))


@mcp.tool()
async def mf_info(
    port: str | None = None, index: int | None = None
) -> str:
    """Identify a MIFARE Classic/Plus card: UID, ATQA/SAK, signature, type."""
    return _trim_session_noise(await _run_pm3("hf mf info", port, index))


if __name__ == "__main__":
    mcp.run()
