import os
from pathlib import Path

# ===== CẤU HÌNH =====

PROJECT_PATH = r"D:\Dreamer\frontend\iot-dashboard-final"
OUTPUT_FILE = "project-frontend.txt"

# 1. Chỉ quét những thư mục chứa code của bạn (Bỏ trống [] nếu muốn quét toàn bộ project)
TARGET_DIRS = ["src", "public", "styles"]

# 2. Các thư mục hệ thống cần bỏ qua
IGNORE_DIRS = {
    "node_modules", ".git", "dist", "build", ".next", ".nuxt",
    ".idea", ".vscode", "__pycache__", ".pytest_cache", ".cache", "coverage"
}

# 3. Danh sách ĐUÔI FILE chứa mã nguồn bạn viết
ALLOWED_EXTENSIONS = {
    ".ts", ".tsx", ".js", ".jsx",
    ".css", ".scss", ".sass", ".html", ".json"
}

# 4. Các FILE CẤU HÌNH hệ thống cần bỏ qua (dù có đúng đuôi file ở trên)
IGNORE_FILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "tsconfig.json", "tsconfig.node.json", "vite.config.ts",
    "vite.config.js", "tailwind.config.js", "tailwind.config.ts",
    "postcss.config.js", ".eslintrc.cjs", ".eslintrc.json",
    "components.json"  # File cấu hình của shadcn/ui nếu có
}


def should_skip_dir(dir_name: str) -> bool:
    return dir_name in IGNORE_DIRS


def should_process_file(file_path: Path) -> bool:
    # Bỏ qua nếu tên file nằm trong danh sách các file cấu hình/hệ thống
    if file_path.name in IGNORE_FILES:
        return False
    # Chỉ xử lý các file có đuôi nằm trong danh sách cho phép (ALLOWED)
    return file_path.suffix.lower() in ALLOWED_EXTENSIONS


def export_project(project_path: str, output_file: str):
    project_root = Path(project_path)

    if not project_root.exists():
        print(f"[ERROR] Không tìm thấy thư mục: {project_path}")
        return

    with open(output_file, "w", encoding="utf-8") as out:
        out.write(f"PROJECT EXPORT\nROOT: {project_root.resolve()}\n\n")

        for root, dirs, files in os.walk(project_root):

            # Lọc bỏ các thư mục không cần thiết (node_modules, dist,...)
            dirs[:] = [d for d in dirs if not should_skip_dir(d)]

            current_path = Path(root)

            # (Tùy chọn) Chỉ lấy code trong các thư mục mục tiêu như 'src/'
            if TARGET_DIRS:
                try:
                    relative_to_root = current_path.relative_to(project_root)
                    parts = relative_to_root.parts
                    # Nếu đang ở trong một thư mục con không thuộc TARGET_DIRS -> Bỏ qua
                    if parts and parts[0] not in TARGET_DIRS:
                        # Vẫn cho phép đọc các file ở ngay root (như App.tsx nếu bạn để ở ngoài)
                        # nhưng nếu đã lọt vào thư mục khác không phải src/ thì skip
                        continue
                except ValueError:
                    pass

            for file_name in sorted(files):
                file_path = current_path / file_name

                # Kiểm tra xem có phải file code mình viết không
                if not should_process_file(file_path):
                    continue

                relative_path = file_path.relative_to(project_root)

                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        content = f.read()

                    out.write("\n")
                    out.write("=" * 50 + "\n")
                    out.write(f"FILE: {relative_path}\n")
                    out.write("=" * 50 + "\n")
                    out.write(content)
                    out.write("\n\n")

                    print(f"[OK] {relative_path}")

                except Exception as e:
                    print(f"[SKIP] {relative_path} -> {e}")

    print("\n===================================")
    print(f"Đã xuất thành công: {output_file}")
    print("===================================")


if __name__ == "__main__":
    export_project(PROJECT_PATH, OUTPUT_FILE)