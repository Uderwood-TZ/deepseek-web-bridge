"""Register the local DeepSeek web bridge in Codex's user MCP configuration."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    root = args.output_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    codex = shutil.which("codex") or shutil.which("codex.exe")
    if not codex:
        parser.error("Codex CLI not found.")
    server = Path(__file__).resolve().parent / "plugins" / "deepseek-web" / "server.py"
    subprocess.run([codex, "mcp", "add", "deepseek-web", "--env",
                    "DEEPSEEK_BRIDGE_ROOT=" + str(root), "--", sys.executable,
                    "-X", "utf8", str(server)], check=True)


if __name__ == "__main__":
    main()
