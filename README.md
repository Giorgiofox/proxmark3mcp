# proxmark3-mcp

MCP server exposing the [Proxmark3](https://github.com/RfidResearchGroup/proxmark3)
`pm3` client to [Claude](https://claude.com/claude-code) (or any MCP host). It lets
the model drive an RFID research device: identify tags, run HF/LF searches, dump
cards, or issue any pm3 command.

> ⚠️ **Authorized use only.** This drives real RFID hardware that can read, write,
> and emulate contactless credentials. Use it only on hardware and cards you own or
> are explicitly authorized to test.

## How it works

Each tool call runs the pm3 client **one-shot** (`pm3 -c "<command>"`): connect,
execute, disconnect. Device access is serialized with a lock — a Proxmark3 accepts
only one client at a time. The server offers a generic `pm3_exec` passthrough for
the full command surface, plus a few curated, typed helpers for common operations.

## Tools

| Tool | Purpose |
|------|---------|
| `pm3_list_devices` | List connected devices and serial ports (`pm3 --list`) |
| `pm3_exec` | Run any pm3 command (e.g. `hf mf autopwn`, `lf hid reader`) |
| `hw_status` | Voltages, antenna, temperature, mode |
| `hw_version` | Firmware / bootrom / FPGA versions, chip info |
| `hf_search` | Search for any 13.56 MHz tag |
| `lf_search` | Search for any 125/134 kHz tag |
| `mf_info` | Identify a MIFARE Classic/Plus card |

Target a specific device with `port` (e.g. `/dev/cu.usbmodemXXXX`) or `index`
(1-based, from `pm3_list_devices`) when more than one is attached.

## Requirements

- A working [Proxmark3 install](https://github.com/RfidResearchGroup/proxmark3)
  with the `pm3` client on your `PATH` (or set `PM3_BIN`).
- Python ≥ 3.10 and [`uv`](https://github.com/astral-sh/uv).

## Install

```bash
git clone https://github.com/Giorgiofox/proxmark3mcp.git
cd proxmark3mcp
uv sync
```

## Run

```bash
uv run server.py        # stdio transport
```

## Register with Claude Code

```bash
claude mcp add proxmark3 -- uv --directory /ABS/PATH/TO/proxmark3mcp run server.py
```

Or add it to your MCP host config manually:

```json
{
  "mcpServers": {
    "proxmark3": {
      "command": "uv",
      "args": ["--directory", "/ABS/PATH/TO/proxmark3mcp", "run", "server.py"]
    }
  }
}
```

## Configuration

Environment variables:

| Var | Default | Notes |
|-----|---------|-------|
| `PM3_BIN` | `pm3` | Path to the pm3 wrapper. Point at a specific build if your client must match the firmware flashed on the device. |
| `PM3_DEFAULT_PORT` | _(unset)_ | Default serial port. If unset, pm3 auto-detects the first device. |
| `PM3_TIMEOUT` | `60` | Default per-command timeout (seconds). |

> If the client and the device firmware are different versions, pm3 reports a
> capabilities mismatch. Keep `PM3_BIN` pointed at a client matching your firmware.

## Safety

`pm3_exec` accepts arbitrary pm3 commands. The command string is passed directly to
`pm3 -c` and is **not** run through a shell (no shell injection), but pm3 itself can
read, write, and emulate cards. Only target hardware and credentials you are
authorized to test.

## License

MIT — see [LICENSE](LICENSE).
