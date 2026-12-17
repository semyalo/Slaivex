"""Desktop launcher for SLAIVX HUB. Runs locally; it does not publish the website."""
import os, threading, time, socket, secrets
from pathlib import Path
from dotenv import load_dotenv

def writable_app_data():
    root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SLAIVX HUB"
    (root / "instance").mkdir(parents=True, exist_ok=True)
    (root / "uploads").mkdir(parents=True, exist_ok=True)
    os.environ["INSTANCE_PATH"] = str(root / "instance")
    os.environ["DATABASE_PATH"] = str(root / "instance" / "slaivx.db")
    os.environ["UPLOAD_PATH"] = str(root / "uploads")
    secret_file = root / "secret_key.txt"
    if not os.environ.get("SECRET_KEY"):
        if not secret_file.exists():
            secret_file.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        os.environ["SECRET_KEY"] = secret_file.read_text(encoding="utf-8").strip()
    return root

def choose_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

def main():
    load_dotenv(Path(__file__).resolve().parent / ".env")
    data_root = writable_app_data()
    db_file = Path(os.environ["DATABASE_PATH"])
    credential_file = data_root / "INITIAL_ADMIN_CREDENTIALS.txt"
    if not db_file.exists() and not os.environ.get("ADMIN_PASSWORD"):
        generated = secrets.token_urlsafe(18)
        os.environ["ADMIN_PASSWORD"] = generated
        credential_file.write_text(
            "SLAIVX HUB initial administrator\n"
            "Email: admin@slaivx.ug\n"
            f"Temporary password: {generated}\n\n"
            "Sign in, change the password, then delete this file.\n",
            encoding="utf-8"
        )

    from waitress import serve
    import webview
    from app import app

    if credential_file.exists():
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo(
                "SLAIVX HUB — first sign-in",
                credential_file.read_text(encoding="utf-8")
            )
            root.destroy()
            credential_file.unlink(missing_ok=True)
        except Exception:
            # Keep the credential file if the popup cannot be shown.
            pass

    port = choose_port()
    thread = threading.Thread(
        target=serve, args=(app,),
        kwargs={"host": "127.0.0.1", "port": port, "threads": 4},
        daemon=True
    )
    thread.start()
    time.sleep(0.8)
    webview.create_window("SLAIVX HUB", f"http://127.0.0.1:{port}",
                          width=1280, height=850, min_size=(900, 650))
    webview.start()

if __name__ == "__main__":
    main()
