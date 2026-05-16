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

4️⃣ IPHONE MTP MODE
   - Transfers directly from iPhone (or any MTP device)
   - No temp folder needed
   - Organizes into YYYY/MM like normal mode
   - Skips duplicates using hash index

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

🔹 IPHONE MTP TRANSFER
python media_organiser.py --iphone -d "DEST"
python media_organiser.py --iphone -d "DEST" --device-path "This PC\Apple iPhone\Internal Storage"

🔹 CHECK IPHONE FOLDER vs DEST
python media_organiser.py --check -d "DEST" --device-path "This PC\Apple iPhone\Internal Storage\202509_b"

🔹 DRY RUN (works with all modes)
--dry-run

------------------------------------------------------------
IMPORTANT
------------------------------------------------------------
- backup_index.json must NOT be deleted
- Rebuild index only once per dataset
- Hash-based → accurate but slower for large files
- For iPhone mode: unlock phone and tap "Trust This Computer"
------------------------------------------------------------
"""

import shutil
from pathlib import Path
from datetime import datetime
import argparse
import re
import hashlib
import json
import time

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
# REBUILD INDEX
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
    print(f"Skipped (duplicates): {skipped_files}")


# =========================================================
# DUPLICATE CLEANER
# =========================================================
def find_and_move_duplicates(scan_folder, dry_run=False):
    scan_folder = Path(scan_folder)
    duplicate_dir = scan_folder.parent / f"{scan_folder.name}_duplicates"

    files = [f for f in scan_folder.rglob("*") if f.is_file()]
    print(f"🔍 Scanning {len(files)} files for duplicates...")

    hash_map = {}
    duplicate_count = 0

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
            duplicate_count += 1

        else:
            hash_map[file_hash] = file

    print("\n✅ Duplicate scan complete:")
    print(f"   Duplicates moved : {duplicate_count}")
    print(f"   Unique files kept: {len(hash_map)}")


# =========================================================
# IPHONE MTP TRANSFER
# =========================================================
def get_mtp_shell_folder(shell, path_parts):
    """
    Navigate Windows Shell namespace to reach an MTP device folder.
    path_parts: list of folder names, e.g. ["This PC", "Apple iPhone", "Internal Storage"]
    The first element must be "This PC" (or equivalent); navigation starts from there.
    """
    folder = shell.NameSpace(0x11)  # 0x11 = CSIDL_DRIVES ("This PC")

    for part in path_parts[1:]:  # Skip "This PC" — already there
        items = folder.Items()
        found = None
        for i in range(items.Count):
            item = items.Item(i)
            if item.Name.strip().lower() == part.strip().lower():
                found = item
                break
        if not found:
            available = [items.Item(i).Name for i in range(items.Count)]
            raise FileNotFoundError(
                f"❌ Could not find '{part}' under '{folder.Title}'\n"
                f"   Available items: {available}\n"
                f"   💡 Check your --device-path spelling exactly matches Windows Explorer."
            )
        folder = shell.NameSpace(found.Path) or shell.NameSpace(found)
        if not folder:
            raise FileNotFoundError(
                f"❌ Could not open folder '{part}'. "
                f"Make sure the iPhone is unlocked and trusted."
            )
    return folder


def collect_mtp_files(folder, shell, current_path=""):
    """Recursively collect all files from an MTP Shell folder."""
    results = []
    items = folder.Items()
    for i in range(items.Count):
        item = items.Item(i)
        item_path = f"{current_path}/{item.Name}"
        if item.IsFolder:
            sub = shell.NameSpace(item.Path) or shell.NameSpace(item)
            if sub:
                results.extend(collect_mtp_files(sub, shell, item_path))
        else:
            results.append((item, item_path))
    return results


def transfer_from_iphone(dest_dir, device_path, dry_run=False):
    """
    Transfer files directly from an MTP device (iPhone) to dest_dir.
    device_path: backslash-separated path e.g. "This PC\\Apple iPhone\\Internal Storage"
    Always copies (files are kept on device).
    """
    try:
        import win32com.client
    except ImportError:
        print("❌ pywin32 is required for iPhone mode.")
        print("   Install it with:  pip install pywin32")
        return

    MEDIA_EXTENSIONS = {".jpg", ".jpeg", ".heic", ".png", ".mp4", ".mov"}

    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    other_dir = dest_dir / "Other_Files"
    index_path = dest_dir / "backup_index.json"

    # Load existing index
    if index_path.exists():
        with open(index_path, "r") as f:
            index = json.load(f)
    else:
        index = {}

    # Parse device path
    path_parts = [p.strip() for p in device_path.replace("/", "\\").split("\\") if p.strip()]
    if not path_parts:
        print("❌ --device-path is empty or invalid.")
        return

    print(f"📱 Connecting to: {' > '.join(path_parts)}")

    shell = win32com.client.Dispatch("Shell.Application")

    try:
        iphone_folder = get_mtp_shell_folder(shell, path_parts)
    except FileNotFoundError as e:
        print(e)
        print("\n💡 Make sure your iPhone is unlocked and you've tapped 'Trust This Computer'.")
        return

    print("📂 Scanning device files (this may take a moment)...")
    all_files = collect_mtp_files(iphone_folder, shell)
    print(f"📁 Found {len(all_files)} files on device")

    new_files = 0
    skipped_files = 0
    errors = 0

    for item, item_path in tqdm(all_files):
        try:
            name = item.Name
            ext = Path(name).suffix.lower()

            # Determine date from Shell metadata (ModifyDate)
            try:
                date_str = item.ModifyDate  # e.g. "16/05/2026 10:30:00"
                date = datetime.strptime(date_str, "%d/%m/%Y %H:%M:%S")
            except Exception:
                date = datetime.now()

            # Determine destination folder
            if ext in MEDIA_EXTENSIONS:
                dest_folder = dest_dir / date.strftime("%Y") / date.strftime("%m")
            else:
                dest_folder = other_dir

            dest_folder.mkdir(parents=True, exist_ok=True)

            if dry_run:
                new_files += 1
                continue

            # CopyHere extracts file from MTP device to local folder
            dest_folder_shell = shell.NameSpace(str(dest_folder))
            dest_folder_shell.CopyHere(item, 4 | 16)  # 4=no progress dialog, 16=yes to all

            # CopyHere is async — wait for file to appear (up to 30s)
            final_path = dest_folder / name
            waited = 0
            while not final_path.exists() and waited < 30:
                time.sleep(0.5)
                waited += 0.5

            if not final_path.exists():
                print(f"⚠️  Timeout waiting for: {name}")
                errors += 1
                continue

            # Hash check after copy to detect duplicates
            file_hash = get_file_hash(final_path)
            if not file_hash:
                errors += 1
                continue

            if file_hash in index:
                # Already backed up — remove the just-copied file
                final_path.unlink()
                skipped_files += 1
                continue

            # Rename if a different file with same name already exists
            if (dest_folder / name).exists() and (dest_folder / name) != final_path:
                counter = 1
                while True:
                    new_name = f"{Path(name).stem}_{counter}{Path(name).suffix}"
                    new_path = dest_folder / new_name
                    if not new_path.exists():
                        final_path.rename(new_path)
                        final_path = new_path
                        break
                    counter += 1

            index[file_hash] = str(final_path)
            new_files += 1

        except Exception as e:
            print(f"❌ Error: {item_path} | {e}")
            errors += 1

    if not dry_run:
        with open(index_path, "w") as f:
            json.dump(index, f, indent=2)

    print("\n✅ iPhone Transfer Complete:")
    print(f"   New files transferred : {new_files}")
    print(f"   Skipped (duplicates)  : {skipped_files}")
    print(f"   Errors                : {errors}")


# =========================================================
# CHECK: IPHONE SUBFOLDER vs DEST INDEX
# =========================================================
def check_iphone_against_dest(dest_dir, device_path, dry_run=False):
    """
    Check whether files in a specific iPhone/MTP folder are already
    present in dest_dir by comparing against backup_index.json.

    Strategy (fast):
      1. Build a filename → hash lookup from the index (instant, no I/O)
      2. For each device file, check by filename first
         - Filename match found → marked as backed up immediately
         - Filename not found   → copy to temp and hash-verify
           (these are the only files that need slow MTP copy)

    Prints:
      - Files already in destination
      - Files NOT in destination (need to be transferred)
    """
    try:
        import win32com.client
    except ImportError:
        print("❌ pywin32 is required for --check mode.")
        print("   Install it with:  pip install pywin32")
        return

    import tempfile

    dest_dir = Path(dest_dir)
    index_path = dest_dir / "backup_index.json"

    if not index_path.exists():
        print("❌ backup_index.json not found in destination.")
        print("   Run --rebuild-index first to generate it.")
        return

    with open(index_path, "r") as f:
        index = json.load(f)

    # Build fast filename lookup set from index values
    # index = { hash: filepath } so we invert to filename → set of hashes
    filename_to_hashes = {}
    for h, path in index.items():
        fname = Path(path).name
        filename_to_hashes.setdefault(fname, set()).add(h)

    print(f"📋 Loaded index: {len(index)} known files, {len(filename_to_hashes)} unique filenames")

    path_parts = [p.strip() for p in device_path.replace("/", "\\").split("\\") if p.strip()]
    if not path_parts:
        print("❌ --device-path is empty or invalid.")
        return

    print(f"📱 Connecting to: {' > '.join(path_parts)}")

    shell = win32com.client.Dispatch("Shell.Application")

    try:
        target_folder = get_mtp_shell_folder(shell, path_parts)
    except FileNotFoundError as e:
        print(e)
        print("\n💡 Make sure your iPhone is unlocked and you've tapped 'Trust This Computer'.")
        return

    print("📂 Scanning device folder...")
    all_files = collect_mtp_files(target_folder, shell)
    print(f"📁 Found {len(all_files)} files on device\n")

    already_backed_up = []   # confirmed by filename (and hash if ambiguous)
    not_backed_up = []       # confirmed not in dest
    errors = []

    # Separate into filename-matched and unmatched upfront
    filename_matched = [(item, p) for item, p in all_files if item.Name in filename_to_hashes]
    unmatched        = [(item, p) for item, p in all_files if item.Name not in filename_to_hashes]

    print(f"⚡ Filename match  : {len(filename_matched)} files (no download needed)")
    print(f"🔍 Need hash check : {len(unmatched)} files (will download to temp)\n")

    # ── Step 1: filename-matched files (instant) ──────────────
    for item, _ in filename_matched:
        already_backed_up.append(item.Name)

    # ── Step 2: unmatched files — hash via temp copy ──────────
    if unmatched and not dry_run:
        temp_dir = Path(tempfile.mkdtemp(prefix="mtp_check_"))
        try:
            print("🔄 Hash-checking unmatched files...")
            for item, item_path in tqdm(unmatched):
                try:
                    name = item.Name
                    temp_folder_shell = shell.NameSpace(str(temp_dir))
                    temp_folder_shell.CopyHere(item, 4 | 16)

                    temp_file = temp_dir / name
                    waited = 0
                    while not temp_file.exists() and waited < 30:
                        time.sleep(0.5)
                        waited += 0.5

                    if not temp_file.exists():
                        errors.append(f"⚠️  Timeout: {name}")
                        continue

                    file_hash = get_file_hash(temp_file)
                    temp_file.unlink()

                    if not file_hash:
                        errors.append(f"⚠️  Could not hash: {name}")
                        continue

                    if file_hash in index:
                        already_backed_up.append(name)
                    else:
                        not_backed_up.append(name)

                except Exception as e:
                    errors.append(f"❌ {item_path} | {e}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    elif unmatched and dry_run:
        # dry-run: treat unmatched filenames as not backed up
        for item, _ in unmatched:
            not_backed_up.append(item.Name)

    # ── Report ──────────────────────────────────────────
    print("\n" + "=" * 50)
    print("✅ ALREADY IN DESTINATION")
    print("=" * 50)
    if already_backed_up:
        for f in already_backed_up:
            print(f"   ✔ {f}")
    else:
        print("   (none)")

    print("\n" + "=" * 50)
    print("❗ NOT IN DESTINATION (need transfer)")
    print("=" * 50)
    if not_backed_up:
        for f in not_backed_up:
            print(f"   ✘ {f}")
    else:
        print("   (none — all files already backed up!)")

    if errors:
        print("\n" + "=" * 50)
        print("⚠️  ERRORS")
        print("=" * 50)
        for e in errors:
            print(f"   {e}")

    print("\n📊 Summary:")
    print(f"   Already backed up : {len(already_backed_up)}")
    print(f"   Need transfer     : {len(not_backed_up)}")
    print(f"   Errors            : {len(errors)}")

    if dry_run:
        print("\n⚠️  Dry run used filename matching (not hash). Run without --dry-run for accurate hash check.")


# =========================================================
# CLI
# =========================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Media Organizer + Incremental Backup + Duplicate Cleaner + iPhone MTP",
        formatter_class=argparse.RawTextHelpFormatter,
    )

    parser.add_argument("-s", "--source", help="Source folder (for organize mode)")
    parser.add_argument("-d", "--dest", help="Destination folder")

    parser.add_argument("--mode", choices=["copy", "move"], default="copy",
                        help=(
                            "Transfer mode (default: copy)\n"
                            "  copy = keep originals in source/device\n"
                            "  move = delete from source/device after transfer\n"
                            "  NOTE: For --iphone, move = copy then delete via Windows Shell"
                        ))
    parser.add_argument("--dry-run", action="store_true",
                        help="Simulate without making any changes")

    parser.add_argument("--duplicate", action="store_true",
                        help="Duplicate scan mode")
    parser.add_argument("--scan_folder",
                        help="Folder to scan for duplicates")

    parser.add_argument("--rebuild-index", action="store_true",
                        help="Rebuild backup_index.json from existing DEST")

    parser.add_argument("--iphone", action="store_true",
                        help="Transfer directly from iPhone/MTP device")
    parser.add_argument("--check", action="store_true",
                        help=(
                            "Check if files in --device-path are already in --dest\n"
                            "Uses hash matching against backup_index.json"
                        ))
    parser.add_argument("--device-path",
                        default=r"This PC\Apple iPhone\Internal Storage",
                        help=(
                            "MTP device path as shown in Windows Explorer\n"
                            r'Default: "This PC\Apple iPhone\Internal Storage"'
                        ))

    args = parser.parse_args()

    if args.rebuild_index:
        if not args.dest:
            raise ValueError("❌ --dest required for --rebuild-index")
        rebuild_index(args.dest, args.dry_run)

    elif args.duplicate:
        if not args.scan_folder:
            raise ValueError("❌ --scan_folder required for --duplicate mode")
        find_and_move_duplicates(args.scan_folder, args.dry_run)

    elif args.check:
        if not args.dest:
            raise ValueError("❌ --dest required for --check mode")
        check_iphone_against_dest(args.dest, args.device_path, args.dry_run)

    elif args.iphone:
        if not args.dest:
            raise ValueError("❌ --dest required for --iphone mode")
        transfer_from_iphone(args.dest, args.device_path, args.dry_run)

    else:
        if not args.source or not args.dest:
            raise ValueError("❌ --source and --dest required for organize mode")
        organize_media(args.source, args.dest, args.mode, args.dry_run)