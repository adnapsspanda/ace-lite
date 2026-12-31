# Platform Support and Setup Caveats

This matrix records what has actually been run. "Verified" is deliberately
narrow: it means the commands in the evidence column were executed on that
environment, not that every feature was exercised.

| Environment | Status | Evidence / scope |
| --- | --- | --- |
| WSL2 on Windows (Arch, x86_64) | **Verified** | `pip install -e .`, `ace-lite --version`, `ace-lite demo`, `index`, `plan`, `examples/minimal/run.sh`, MCP `--self-test` and a real stdio client handshake, all on 2026-12-31 with Python 3.14.10 |
| Native Linux (non-WSL) | **Unverified** | Not run for this documentation pass |
| macOS (Intel or Apple silicon) | **Unverified** | Not run for this documentation pass |
| Windows, PowerShell (native) | **Unverified** | Not run for this documentation pass |
| Other WSL distributions | **Unverified** | Only the WSL2 environment above was tested |
| Python 3.10-3.13 | **Unverified** | `pyproject.toml` requires 3.10+; only 3.14.10 was run here |
| Python 3.14 | Verified on WSL2 only | Same run as the first row |

Do not turn this table into a support promise. If you need a platform to be
listed as verified, run the commands and add the evidence.

## What "verified on WSL2" covered

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
ace-lite --version        # ace-lite, version 0.4.0
ace-lite demo
bash examples/minimal/run.sh
ace-lite-mcp --self-test  # ok=true, stdio_session_health.status="ok"
```

The MCP check also included starting the server over stdio from a client with an
absolute `command`, `--root`, and `--skills-dir`, and listing its tools. That is
the same path a desktop MCP host uses, but it is not a test of any particular
third-party host.

## Windows and PowerShell notes

These notes are **unverified**. They describe where Windows users commonly get
stuck; they are not a tested recipe.

- **Activation.** The README shows `.venv\Scripts\activate` for cmd.exe. In
  PowerShell the script is `.venv\Scripts\Activate.ps1`. If PowerShell refuses
  to run it because of its execution policy, that is a shell policy issue, not
  an ACE-Lite error. Use a policy you understand or call the interpreter
  directly; this documentation pass did not test a policy change.
- **Entry points.** A venv install puts `ace-lite.exe` and `ace-lite-mcp.exe`
  under `.venv\Scripts\`. If `ace-lite` is not found, call
  `.venv\Scripts\python.exe -m ace_lite ...` or use the absolute `.exe` path.
- **Paths in JSON.** Backslashes are escape characters in JSON. A Windows path
  in an MCP config must be written with doubled backslashes
  (`C:\\Users\\you\\repo`) or forward slashes if the client accepts them. This
  pass did not test either form with a Windows client.
- **Absolute paths.** The same rule as Linux applies: an MCP client may start
  the server from another directory, so relative `--root` and `--skills-dir`
  values are fragile. Use absolute paths.
- **`run.sh`.** `examples/minimal/run.sh` is a Bash script. On native Windows it
  needs Git Bash or WSL; PowerShell cannot run it directly. Running the
  underlying `ace-lite index` and `ace-lite plan-quick` commands by hand is the
  portable alternative, but that path was not tested on Windows here.
- **Long paths and case.** Windows path-length limits and case-insensitive
  comparisons were not tested. Do not assume Linux behavior transfers.

## macOS notes

Unverified. The expected differences are the virtual environment location
(`.venv/bin/` rather than `.venv\Scripts\`) and the fact that `bash` is available
by default. No macOS-specific command is claimed to work here.

## WSL notes

WSL2 behaved like the Linux environment above. Two WSL-specific cautions:

- Keep the checkout inside the WSL filesystem if you care about indexing speed.
  Crossing into `/mnt/c/...` was not benchmarked here.
- An MCP host running on Windows may launch a WSL command differently from a
  host running inside WSL. Use absolute paths and verify the process starts.

If your platform is not listed as verified, start with the
[Troubleshooting](../guides/TROUBLESHOOTING.md) checks and report the exact environment
with any issue.
