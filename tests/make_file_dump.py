import os
from pathlib import Path

# ==================================================
# CONFIG
# ==================================================

# Thư mục cần export
PROJECT_ROOT = Path(r"D:\Dreamer\python\project\dashboard")

# Thư mục chứa file script
SCRIPT_DIR = Path(__file__).resolve().parent

# File output sẽ nằm cùng thư mục với script
OUTPUT_FILE = SCRIPT_DIR / "project_dump_create_dataset.txt"

EXCLUDE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".idea",
    ".vscode",
    "node_modules",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    "uploads",
    "tests"
}

EXCLUDE_FILES = {
    OUTPUT_FILE.name
}

INCLUDE_EXTENSIONS = {
    ".py",
    ".txt",
    ".md",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".env",
    ".html",
    ".css",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".sql",
    ".sh",
    ".bat",
    ".ps1"
}


# ==================================================
# BUILD PROJECT TREE
# ==================================================

def generate_tree(root: Path) -> str:
    lines = []

    def walk(directory: Path, prefix=""):
        entries = sorted(
            [
                e for e in directory.iterdir()
                if e.name not in EXCLUDE_DIRS
                and e.name not in EXCLUDE_FILES
            ],
            key=lambda x: (x.is_file(), x.name.lower())
        )

        for index, entry in enumerate(entries):
            is_last = index == len(entries) - 1
            connector = "└── " if is_last else "├── "

            lines.append(f"{prefix}{connector}{entry.name}")

            if entry.is_dir():
                extension = "    " if is_last else "│   "
                walk(entry, prefix + extension)

    lines.append(root.name)
    walk(root)

    return "\n".join(lines)


# ==================================================
# DUMP SOURCE
# ==================================================

with open(OUTPUT_FILE, "w", encoding="utf-8") as output:

    output.write("=" * 120 + "\n")
    output.write("PROJECT STRUCTURE\n")
    output.write("=" * 120 + "\n\n")

    output.write(generate_tree(PROJECT_ROOT))
    output.write("\n\n")

    output.write("=" * 120 + "\n")
    output.write("PROJECT SOURCE CODE\n")
    output.write("=" * 120 + "\n\n")

    total_files = 0

    for root, dirs, files in os.walk(PROJECT_ROOT):

        dirs[:] = [
            d for d in dirs
            if d not in EXCLUDE_DIRS
        ]

        for file in sorted(files):

            if file in EXCLUDE_FILES:
                continue

            file_path = Path(root) / file

            suffix = file_path.suffix.lower()

            if (
                suffix not in INCLUDE_EXTENSIONS
                and file not in {".env", ".env.example"}
            ):
                continue

            relative_path = file_path.relative_to(PROJECT_ROOT)

            output.write("\n")
            output.write("=" * 120 + "\n")
            output.write(f"FILE: {relative_path}\n")
            output.write("=" * 120 + "\n\n")

            try:
                with open(file_path, "r", encoding="utf-8") as source:
                    output.write(source.read())
                total_files += 1

            except UnicodeDecodeError:
                output.write("[SKIPPED - BINARY OR NON UTF8 FILE]\n")

            except Exception as e:
                output.write(f"[ERROR READING FILE] {e}\n")

            output.write("\n\n")

print("\n" + "=" * 60)
print(f"SUCCESS: {OUTPUT_FILE}")
print(f"FILES EXPORTED: {total_files}")
print("=" * 60)