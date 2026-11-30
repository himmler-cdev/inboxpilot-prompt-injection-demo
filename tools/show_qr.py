"""Print the submission URL (this Mac's LAN IP) and open a big QR code page.

    uv run python tools/show_qr.py
"""

import socket
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import qr  # noqa: E402

PORT = 9955
sys.stdout.reconfigure(line_buffering=True)   # keep the Tilt log in order


def lan_ip() -> str:
    for interface in ("en0", "en1"):        # en0 = Wi-Fi on most Macs, en1 on some
        ip = subprocess.run(["ipconfig", "getifaddr", interface], capture_output=True, text=True).stdout.strip()
        if ip:
            return ip
    sys.exit("No LAN IP found (en0/en1). Is the Mac connected to the lab Wi-Fi?")


def form_is_up() -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


if __name__ == "__main__":
    url = f"http://{lan_ip()}:{PORT}"
    print(f"\n  Submission URL:  {url}\n", flush=True)
    if not form_is_up():
        print("  WARNING: nothing listens on port 9955. Start the 'submit' resource first.\n")
    page = Path(tempfile.gettempdir()) / "inboxpilot-qr.html"
    page.write_text(f"""<!doctype html><html><head><meta charset='utf-8'><title>Send your attack</title>
<style>body{{margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;
justify-content:center;background:#fff;color:#000;font-family:-apple-system,sans-serif}}
svg{{width:min(70vh,90vw);height:auto}} h1{{font-size:5vh;margin:2vh}} p{{font-size:6vh;font-weight:800;margin:1vh}}
</style></head><body><h1>📬 Hack Anna's InboxPilot</h1>{qr.svg(url)}<p>{url}</p>
<h1 style='font-size:3vh;font-weight:400'>Same Wi-Fi as the projector Mac · fictional demo</h1></body></html>""",
                    encoding="utf-8")
    subprocess.run(["open", str(page)])
    print(f"  QR page opened: {page}")
