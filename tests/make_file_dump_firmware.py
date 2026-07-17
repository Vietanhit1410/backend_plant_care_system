import sys
from pathlib import Path

USER_DIRS = {
    "src",
    "include",
    "lib",
}

ROOT_FILES = {
    "platformio.ini",
    "CMakeLists.txt",
}

TEXT_EXTS = {
    ".c", ".cpp", ".h", ".hpp",
    ".ino",
    ".py",
    ".json",
    ".yaml", ".yml",
    ".ini",
    ".txt",
    ".md"
}


def build_tree(directory, prefix=""):
    lines = []

    items = sorted(
        directory.iterdir(),
        key=lambda p: (p.is_file(), p.name.lower())
    )

    for index, item in enumerate(items):
        is_last = index == len(items) - 1

        branch = "└── " if is_last else "├── "
        lines.append(prefix + branch + item.name)

        if item.is_dir():
            extension = "    " if is_last else "│   "
            lines.extend(
                build_tree(item, prefix + extension)
            )

    return lines


def dump_project(project_root: Path):
    script_dir = Path(__file__).resolve().parent
    output_file = script_dir / "project_dump_create_dataset.txt"
    with open(output_file, "w", encoding="utf-8") as out:

        # ===== TREE =====

        out.write("PROJECT TREE\n")
        out.write("=" * 80 + "\n")
        out.write(project_root.name + "\n")

        for folder in sorted(USER_DIRS):

            path = project_root / folder

            if not path.exists():
                continue

            out.write(f"├── {folder}\n")

            for line in build_tree(path, "│   "):
                out.write(line + "\n")

        for file_name in sorted(ROOT_FILES):
            if (project_root / file_name).exists():
                out.write(f"├── {file_name}\n")

        out.write("\n\n")

        # ===== FILE CONTENT =====

        out.write("=" * 80 + "\n")
        out.write("SOURCE FILES\n")
        out.write("=" * 80 + "\n\n")

        # platformio.ini, CMakeLists.txt

        for file_name in ROOT_FILES:

            file_path = project_root / file_name

            if not file_path.exists():
                continue

            out.write("=" * 80 + "\n")
            out.write(
                f"FILE: {file_path.relative_to(project_root)}\n"
            )
            out.write("=" * 80 + "\n\n")

            out.write(
                file_path.read_text(
                    encoding="utf-8",
                    errors="ignore"
                )
            )

            out.write("\n\n")

        # src/include/lib

        for folder in USER_DIRS:

            base = project_root / folder

            if not base.exists():
                continue

            for file_path in sorted(base.rglob("*")):

                if not file_path.is_file():
                    continue

                if file_path.suffix.lower() not in TEXT_EXTS:
                    continue

                out.write("=" * 80 + "\n")
                out.write(
                    f"FILE: {file_path.relative_to(project_root)}\n"
                )
                out.write("=" * 80 + "\n\n")

                try:
                    out.write(
                        file_path.read_text(
                            encoding="utf-8",
                            errors="ignore"
                        )
                    )
                except Exception as e:
                    out.write(f"ERROR: {e}")

                out.write("\n\n")

    print(f"Done: {output_file}")


def main():

    if len(sys.argv) < 2:
        print("Usage:")
        print("python dump_project.py <project_path>")
        return

    project_path = Path(sys.argv[1]).resolve()

    if not project_path.exists():
        print("Project path not found!")
        return

    dump_project(project_path)


if __name__ == "__main__":
    main()

    # python tests/make_file_dump_firmware.py "D:\Dreamer\arduino\project\leeva_datn"