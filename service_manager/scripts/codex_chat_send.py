"""Send local files to the token owner's private System room via chat_send.

Use the portal venv. Example: python scripts/codex_chat_send.py --reply-to 87 plot.png table.csv
"""
import argparse
import base64
from pathlib import Path

import chat_relay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reply-to", required=True, type=int)
    parser.add_argument("--text", default="")
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    if len(args.files) > 10 or sum(f.stat().st_size for f in args.files) > 20 * 1024**2:
        parser.error("Up to 10 files and 20 MiB total")
    chat_relay.URL = "http://127.0.0.1:8025"
    token = (chat_relay.HOME / "mcp-token").read_text().strip()
    files = [{"name": f.name, "data": base64.b64encode(f.read_bytes()).decode()} for f in args.files]
    print(chat_relay.mcp(token, "chat_send", room="system", reply_to=args.reply_to,
                         text=args.text, attachments=files))


if __name__ == "__main__":
    main()
