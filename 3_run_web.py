"""Start the Dry Run website on your laptop.

    python 3_run_web.py              # opens http://localhost:8000
    python 3_run_web.py --port 9000
    python 3_run_web.py --share      # also reachable from phones/laptops on the same Wi-Fi*

* Browsers only allow camera/microphone on https or on localhost, so other
  devices need an https tunnel (see DEPLOY.md). --share is mainly for
  checking the pages from another device.
"""
import argparse
import threading
import webbrowser


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--share", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    import uvicorn
    host = "0.0.0.0" if a.share else "127.0.0.1"
    url = f"http://localhost:{a.port}"
    if not a.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"\nDry Run is running at {url}   (Ctrl+C to stop)\n")
    uvicorn.run("server.app:app", host=host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
