"""Start the local sample. All instance state stays in the ignored .private folder."""
import argparse
import os
from pathlib import Path
import sys
import threading
import webbrowser

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "portal"))
import server
import provision
from waitress import serve


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18579)
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    if not 1024 <= options.port < 65536:
        parser.error("Choose a port between 1024 and 65535.")
    url = f"http://127.0.0.1:{options.port}"
    private = Path(os.environ.get("MOYAN_PRIVATE_DIR") or (ROOT / ".private")).resolve()
    if not private.exists():
        provision.ORIGIN = url
        provision.provision(private)
    expected = [private / "data/center.db", private / "data/vault.key", private / "accounts.html"]
    if not all(item.is_file() for item in expected):
        parser.error("Incomplete private directory. Restore the entire original directory.")
    accounts = private / "accounts.html"
    import re
    contents = accounts.read_text("utf8")
    adjusted = re.sub(r'http://127[.]0[.]0[.]1:[0-9]+/(?:#experience)?',url+"/#experience",contents)
    if adjusted != contents:
        accounts.write_text(adjusted, "utf8")
    server.EXPERIENCE = True
    server.init(private / "data", [url])
    print("Moyan",url+"/#experience",flush=True)
    print("Use the local .private/accounts.html file. Keep it private.",flush=True)
    if not options.no_browser:
        def show():
            webbrowser.open(accounts.as_uri())
            webbrowser.open(url + "/#experience")
        threading.Timer(1.2, show).start()
    serve(server.app, host="127.0.0.1",port=options.port,threads=8,
          max_request_body_size=server.MAX_IN,channel_timeout=100,connection_limit=80)


if __name__ == "__main__":
    main()
