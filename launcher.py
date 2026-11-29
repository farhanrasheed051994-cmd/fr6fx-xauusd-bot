import os
import sys
import time
import socket
import subprocess

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHON_EXE = sys.executable
PORT = int(os.environ.get("FR6FX_PORT", "8501"))


def is_port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    os.chdir(APP_DIR)

    # Start Streamlit server silently in background if not already running
    if not is_port_open(PORT):
        subprocess.Popen(
            [
                PYTHON_EXE, "-m", "streamlit", "run", "desktop_app.py",
                "--server.port", str(PORT),
                "--server.headless", "true",
                "--browser.gatherUsageStats", "false",
            ],
            cwd=APP_DIR,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        for _ in range(25):
            if is_port_open(PORT):
                break
            time.sleep(0.4)

    url = f"http://127.0.0.1:{PORT}"

    # Open as a clean standalone desktop app window (Edge or Chrome --app mode)
    browsers = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]
    for b in browsers:
        if os.path.exists(b):
            subprocess.Popen([b, f"--app={url}", "--window-size=1440,900"])
            return

    os.startfile(url)


if __name__ == "__main__":
    main()
