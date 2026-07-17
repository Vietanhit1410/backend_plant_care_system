import os
import re
import subprocess
import uvicorn

from app.core.config import settings


def update_env_file(new_domain: str):
    env_path = ".env"

    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        with open(env_path, "w", encoding="utf-8") as f:
            for line in lines:
                if line.startswith("BACKEND_URL="):
                    f.write(f"BACKEND_URL=https://{new_domain}\n")
                else:
                    f.write(line)

    settings.BACKEND_URL = f"https://{new_domain}"

    print(f"✅ BACKEND_URL = {settings.BACKEND_URL}")


def start_cloudflared():
    print("⏳ Đang dọn Tunnel cũ...")

    if os.name == "nt":
        os.system("taskkill /f /im cloudflared.exe >nul 2>&1")
    else:
        os.system("pkill -f cloudflared >/dev/null 2>&1")

    print("🌐 Đang tạo Tunnel mới...")

    process = subprocess.Popen(
        [
            "cloudflared",
            "tunnel",
            "--url",
            "http://localhost:8000"
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1
    )

    for line in process.stdout:

        print(line, end="")

        match = re.search(
            r"https://([a-zA-Z0-9-]+\.trycloudflare\.com)",
            line
        )

        if match:

            domain = match.group(1)

            print(f"\n🎉 Domain mới: {domain}")

            update_env_file(domain)

            return process

    raise RuntimeError("Không lấy được Cloudflare Domain")


if __name__ == "__main__":

    cf_process = start_cloudflared()

    print("\n🚀 Khởi động FastAPI...\n")

    try:

        uvicorn.run(
            "app.main:app",
            host="0.0.0.0",
            port=8000,
            reload=False
        )

    finally:

        print("\n🛑 Đóng Cloudflared...")

        cf_process.kill()