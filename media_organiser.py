"""
📂 Incremental Media Organizer + Duplicate Cleaner + Index Rebuilder

------------------------------------------------------------
MODES
------------------------------------------------------------

1️⃣ ORGANIZE + INCREMENTAL BACKUP (default)
   - Organizes media into YYYY/MM
   - Moves other files to Other_Files/
   - Avoids duplicates using hash index

2️⃣ DUPLICATE CLEANER MODE
   - Scans an existing folder
   - Moves duplicate files to:
     <folder>_duplicates/

3️⃣ REBUILD INDEX MODE (ONE-TIME USE)
   - Rebuilds backup_index.json from existing DEST
   - Use when you already have a backup but no index

------------------------------------------------------------
USAGE
------------------------------------------------------------

🔹 ORGANIZE MODE
python media_organiser.py -s "SOURCE" -d "DEST" --mode copy

🔹 INCREMENTAL RUN
python media_organiser.py -s "SOURCE" -d "DEST" --mode copy

🔹 DUPLICATE CLEANER
python media_organiser.py --duplicate --scan_folder "DEST"

🔹 REBUILD INDEX (IMPORTANT FIRST STEP IF INDEX MISSING)
python media_organiser.py -d "DEST" --rebuild-index

🔹 DRY RUN
--dry-run

------------------------------------------------------------
IMPORTANT
------------------------------------------------------------
- backup_index.json must NOT be deleted
- Rebuild index only once per dataset
- Hash-based → accurate but slower for large files
------------------------------------------------------------
"""

import shutil
from pathlib import Path
from datetime import datetime
import argparse
import re
import hashlib
import json

import exifread
from tqdm import tqdm


# =========================================================
# COMMON: HASH
# =========================================================
def get_file_hash(file_path, chunk_size=8192):
    hash_obj = hashlib.sha256()
    try:
        with open(file_path, "rb") as f:
            while chunk := f.read(chunk_size):
                hash_obj.update(chunk)
        return hash_obj.hexdigest()
    except:
        return None


# =========================================================
# REBUILD INDEX (NEW)
# =========================================================
def rebuild_index(dest_dir, dry_run=False):
    dest_dir = Path(dest_dir)
    index_path = dest_dir / "backup_index.json"

    files = [f for f in dest_dir.rglob("*") if f.is_file()]
    print(f"🔄 Rebuilding index from {len(files)} files...")

    index = {}

    for file in tqdm(files):
        if file.name == "backup_index.json":
            continue

        file_hash = get_file_hash(file)
        if not file_hash:
            continue

        index[file_hash] = str(file)

    if not dry_run:
        with open(index_path, "w") as f:
            json.dump(index, f, indent=2)

    print(f"✅ Index rebuilt with {len(index)} entries")


# =========================================================
# ORGANIZE + INCREMENTAL BACKUP
# =========================================================
def organize_media(source_dir, dest_dir, mode="move", dry_run=False):
    EXIF_EXTENSIONS = {".jpg", ".jpeg", ".heic"}
    MEDIA_EXTENSIONS = EXIF_EXTENSIONS | {".png", ".mp4", ".mov"}

    source_dir = Path(source_dir)
    dest_dir = Path(dest_dir)
    other_dir = dest_dir / "Other_Files"
    index_path = dest_dir / "backup_index.json"

    def load_index():
        if index_path.exists():
            with open(index_path, "r") as f:
                return json.load(f)
        return {}

    def save_index(index):
        with open(index_path, "w") as f:
            json.dump(index, f, indent=2)

    index = load_index()

    def get_exif_date(file_path):
        try:
            with open(file_path, "rb") as f:
                tags = exifread.process_file(
                    f, stop_tag="EXIF DateTimeOriginal", details=False
                )
                date_str = str(tags.get("EXIF DateTimeOriginal"))
                if date_str and date_str != "None":
                    return datetime.strptime(date_str, "%Y:%m:%d %H:%M:%S")
        except:
            pass
        return None

    def get_date_from_filename(file_path):
        name = file_path.name

        match1 = re.search(r"(\d{4})(\d{2})(\d{2})", name)
        if match1:
            try:
                return datetime(*map(int, match1.groups()))
            except:
                pass

        match2 = re.search(r"(\d{4})-(\d{2})-(\d{2})", name)
        if match2:
            try:
                return datetime(*map(int, match2.groups()))
            except:
                pass

        return None

    def get_file_date(file_path):
        return datetime.fromtimestamp(file_path.stat().st_mtime)

    def extract_date(file_path):
        ext = file_path.suffix.lower()

        if ext in EXIF_EXTENSIONS:
            exif_date = get_exif_date(file_path)
            if exif_date:
                return exif_date

        name_date = get_date_from_filename(file_path)
        if name_date:
            return name_date

        return get_file_date(file_path)

    def build_destination(date):
        return dest_dir / date.strftime("%Y") / date.strftime("%m")

    def resolve_duplicate(dest_folder, filename):
        dest_path = dest_folder / filename
        if not dest_path.exists():
            return dest_path

        counter = 1
        while True:
            new_name = f"{Path(filename).stem}_{counter}{Path(filename).suffix}"
            new_path = dest_folder / new_name
            if not new_path.exists():
                return new_path
            counter += 1

    def transfer_file(src, dest_folder):
        dest_folder.mkdir(parents=True, exist_ok=True)
        dest_path = resolve_duplicate(dest_folder, src.name)

        if not dry_run:
            if mode == "move":
                shutil.move(str(src), str(dest_path))
            else:
                shutil.copy2(str(src), str(dest_path))

    files = [f for f in source_dir.rglob("*") if f.is_file()]
    print(f"📁 Found {len(files)} files")

    new_files = 0
    skipped_files = 0

    for file in tqdm(files):
        try:
            file_hash = get_file_hash(file)
            if not file_hash:
                continue

            if file_hash in index:
                skipped_files += 1
                continue

            ext = file.suffix.lower()

            if ext in MEDIA_EXTENSIONS:
                date = extract_date(file)
                dest_folder = build_destination(date)
            else:
                dest_folder = other_dir

            transfer_file(file, dest_folder)

            index[file_hash] = str(file)
            new_files += 1

        except Exception as e:
            print(f"❌ Error: {file} | {e}")

    if not dry_run:
        save_index(index)

    print("\n✅ Summary:")
    print(f"New files processed: {new_files}")
    print(f"Skipped: {skipped_files}")


# =========================================================
# DUPLICATE CLEANER
# =========================================================
def find_and_move_duplicates(scan_folder, dry_run=False):
    scan_folder = Path(scan_folder)
    duplicate_dir = scan_folder.parent / f"{scan_folder.name}_duplicates"

    files = [f for f in scan_folder.rglob("*") if f.is_file()]
    print(f"🔍 Scanning {len(files)} files for duplicates...")

    hash_map = {}
    duplicate_count = 0          # 👈 add this

    for file in tqdm(files):
        file_hash = get_file_hash(file)

        if not file_hash:
            continue

        if file_hash in hash_map:
            duplicate_dir.mkdir(parents=True, exist_ok=True)

            dest_path = duplicate_dir / file.name
            counter = 1
            while dest_path.exists():
                dest_path = duplicate_dir / f"{file.stem}_{counter}{file.suffix}"
                counter += 1

            if not dry_run:
                shutil.move(str(file), str(dest_path))

            print(f"🗑 Moved duplicate: {file.name}")
            duplicate_count += 1  # 👈 add this

        else:
            hash_map[file_hash] = file

    # 👇 add this block
    print("\n✅ Duplicate scan complete:")
    print(f"   Duplicates moved : {duplicate_count}")
    print(f"   Unique files kept: {len(hash_map)}")


# =========================================================
# CLI
# =========================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Media Organizer + Incremental Backup + Duplicate Cleaner",
        formatter_class=argparse.RawTextHelpFormatter,
    )

    parser.add_argument("-s", "--source", help="Source folder")
    parser.add_argument("-d", "--dest", help="Destination folder")

    parser.add_argument("--mode", choices=["copy", "move"], default="move")
    parser.add_argument("--dry-run", action="store_true")

    parser.add_argument("--duplicate", action="store_true", help="Duplicate scan mode")
    parser.add_argument("--scan_folder", help="Folder to scan for duplicates")

    parser.add_argument("--rebuild-index", action="store_true", help="Rebuild backup index")

    args = parser.parse_args()

    if args.rebuild_index:
        if not args.dest:
            raise ValueError("❌ --dest required for rebuild-index")
        rebuild_index(args.dest, args.dry_run)

    elif args.duplicate:
        if not args.scan_folder:
            raise ValueError("❌ --scan_folder required for duplicate mode")
        find_and_move_duplicates(args.scan_folder, args.dry_run)

    else:
        if not args.source or not args.dest:
            raise ValueError("❌ --source and --dest required")
        organize_media(args.source, args.dest, args.mode, args.dry_run)