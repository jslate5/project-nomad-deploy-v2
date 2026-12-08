"""Assemble and inspect a raw UEFI installer from the verified offline cache."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
from types import SimpleNamespace

import content
import provision
import upstream
from fetch import reconcile
from nomad import GIB, capacity, volume, write_json

HERE = Path(__file__).resolve().parent
INSTALLER = HERE / "installer"
MIB = 1024**2
SECTOR = 512
ESP_SIZE = 128 * MIB
DATA_START = MIB + ESP_SIZE
EFI_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
DATA_TYPE = "0fc63daf-8483-4772-8e79-3d69d8477de4"
EFI_PATH = Path("EFI/BOOT/BOOTX64.EFI")
ISO_PATH = "ubuntu/" + upstream.ISO
RUNTIME_FILES = (
    "nomad.py", "upstream.py", "provision.py", "content.py", "target/activate.mjs",
    "target/http-preload.mjs", "target/nomad-provision.service", "target/nomad.desktop",
)


def run(*command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def output(*command):
    return subprocess.check_output(command, text=True).strip()


def derive_world(args, planet, work, expected_archive):
    # Reuse Task 3's derivation for the matching locked planet and version.
    existing = args.workspace / "task3/world.pmtiles"
    task3_planet = "blake3:275cb5f132a56939af766aed00edea8c5d778d26c598f5e04228ead2974502f8"
    if planet["digest"] == task3_planet and existing.is_file():
        provision.check_world(existing, planet)
        if provision.digest(existing) == "8b960261bd3e7ad0bbc0fce52ca6b9966e43d9dc24ba38090a777c3b36a46bbd":
            return existing

    archive = args.cache / upstream.IMAGE_ARCHIVE
    if provision.digest(archive) != expected_archive["sha256"]:
        raise ValueError("The cached image archive SHA-256 differs from the verified manifest.")
    tool = work / "pmtiles"
    with tarfile.open(archive, "r:") as images:
        manifest = json.load(images.extractfile("manifest.json"))
        layers = next(image["Layers"] for image in manifest if provision.ADMIN in image["RepoTags"])
        for layer in reversed(layers):
            with tarfile.open(fileobj=images.extractfile(layer), mode="r|*") as contents:
                member = next((entry for entry in contents
                               if entry.name.removeprefix("./") == "usr/local/bin/pmtiles"), None)
                if member:
                    with tool.open("wb") as stream:
                        shutil.copyfileobj(contents.extractfile(member), stream)
                    break
    if not tool.is_file():
        raise ValueError("The pinned Command Center image does not contain PMTiles.")
    tool.chmod(0o755)
    world = work / "world.pmtiles"
    zoom = planet["derived_basemap"]["maxzoom"]
    run(tool, "extract", args.cache / planet["destination"], world, f"--maxzoom={zoom}")
    provision.check_world(world, planet)
    return world


def boot_files(work, fs_uuid, iso, iso_source):
    boot = work / "boot"
    boot.mkdir()
    cpio = boot / "nomad.cpio"
    overlay = work / "initrd"
    extracted = work / "stock-initrd"
    run("xorriso", "-osirrox", "on", "-indev", iso_source, "-extract", "/casper/initrd", extracted)
    unpacked = work / "unpacked"
    run("unmkinitramfs", extracted, unpacked)
    order = next(unpacked.glob("**/scripts/casper-bottom/ORDER"))
    hook = overlay / "scripts/casper-bottom/98nomad"
    hook.parent.mkdir(parents=True)
    shutil.copyfile(INSTALLER / "casper-hook", hook)
    hook.chmod(0o755)
    (hook.parent / "ORDER").write_text(order.read_text() + '\n/scripts/casper-bottom/98nomad "$@"\n')
    shutil.copyfile(INSTALLER / "autoinstall.json", overlay / "nomad-autoinstall.json")
    shutil.copyfile(INSTALLER / "install.py", overlay / "nomad-install.py")
    members = ("scripts", "scripts/casper-bottom", "scripts/casper-bottom/98nomad",
               "scripts/casper-bottom/ORDER", "nomad-autoinstall.json", "nomad-install.py")
    with cpio.open("wb") as stream:
        run("cpio", "--quiet", "--create", "--format=newc", "--owner=0:0",
            cwd=overlay, input="\n".join(members) + "\n", text=True, stdout=stream)

    scan_path = f"/boot/{fs_uuid}.iso"
    (boot / Path(scan_path).name).symlink_to(f"../payload/{iso}")
    config = work / "grub.cfg"
    config.write_text((INSTALLER / "grub.cfg").read_text().replace("@UUID@", fs_uuid)
                      .replace("@ISO@", f"/payload/{iso}").replace("@SCAN@", scan_path))
    run("grub-script-check", config)
    efi = work / "BOOTX64.EFI"
    modules = "part_gpt fat ext2 iso9660 loopback linux normal search search_fs_uuid test"
    run("grub-mkstandalone", "--format=x86_64-efi", "--disable-shim-lock",
        "--fonts=", "--locales=", "--themes=", "--install-modules=" + modules,
        "--modules=" + modules, "--output", efi, f"boot/grub/grub.cfg={config}")
    return boot, efi


def partition_table(image, size, data_size):
    run("sfdisk", "--verify", image)
    table = json.loads(output("sfdisk", "--json", image))["partitiontable"]
    expected = [(MIB, ESP_SIZE, EFI_TYPE, "NOMAD EFI"), (DATA_START, data_size, DATA_TYPE, "NOMAD Payload")]
    found = [(p["start"] * SECTOR, p["size"] * SECTOR, p["type"].lower(), p["name"])
             for p in table["partitions"]]
    if (table["label"] != "gpt" or table["sectorsize"] != SECTOR or found != expected
            or image.stat().st_size != size):
        raise ValueError("Installer image GPT layout differs from the planned layout.")
    return table


@contextmanager
def image_partition(image, mountpoint, partition, *, format_command=None, filesystem=None):
    loop = output("losetup", "--find", "--show", "--nooverlap", "--direct-io=on",
                  "--offset", str(partition["start"] * SECTOR),
                  "--sizelimit", str(partition["size"] * SECTOR), image)
    try:
        if format_command:
            signature = subprocess.run(["blkid", "-p", "-s", "TYPE", "-o", "value", loop],
                                       text=True, capture_output=True)
            if signature.returncode == 2:
                run(*format_command, loop)
            elif signature.returncode or signature.stdout.strip() != filesystem:
                raise ValueError(f"Unexpected filesystem signature on image partition {partition['name']}")
        mountpoint.mkdir(exist_ok=True)
        run("mount", "-o", "noatime,nodev,nosuid", loop, mountpoint)
        try:
            yield mountpoint
        finally:
            run("umount", mountpoint)
    finally:
        run("losetup", "--detach", loop)


def check_space(args, additional):
    free = shutil.disk_usage(args.output).free
    if free < additional:
        raise ValueError(f"Output volume has {free:,} bytes free. Build needs {additional:,} additional bytes.")
    if shutil.disk_usage(args.workspace).free < GIB:
        raise ValueError("Linux workspace needs at least 1 GiB free for build tools and temporary files.")


def create_partial(path, size):
    with path.open("xb") as stream:
        if volume(path):
            # NTFS otherwise zero-fills hundreds of GB when sfdisk writes its backup GPT.
            try:
                windows_path = output("wslpath", "-w", path)
                run("/mnt/c/Windows/System32/fsutil.exe", "sparse", "setflag", windows_path,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.CalledProcessError):
                print("Windows sparse-file support unavailable. Output allocation may take longer.", flush=True)
        stream.truncate(size)


def assemble(args, lock, files, inventory, catalog, work, world, lock_path, manifest_path):
    logical_bytes = sum(record["bytes"] for record in files.values())
    # Allow space for filesystem metadata, partially filled blocks and derived files.
    data_size = ((logical_bytes + logical_bytes // 50 + GIB + MIB - 1) // MIB) * MIB
    size = DATA_START + data_size + MIB
    image = args.output / "nomad-installer.img"
    partial = image.with_suffix(".img.partial")
    state_path = image.with_suffix(".img.partial.json")
    state = {"version": 1, "cache_manifest_sha256": inventory["manifest_sha256"], "bytes": size}
    fresh = not partial.exists()
    if fresh:
        check_space(args, size)
        create_partial(partial, size)
        script = (f"label: gpt\nunit: sectors\n\n"
                  f"start={MIB // SECTOR}, size={ESP_SIZE // SECTOR}, type={EFI_TYPE}, name=\"NOMAD EFI\"\n"
                  f"start={DATA_START // SECTOR}, size={data_size // SECTOR}, type={DATA_TYPE}, name=\"NOMAD Payload\"\n")
        run("sfdisk", "--no-reread", "--no-tell-kernel", partial, input=script, text=True)
        write_json(state_path, state)
    elif not state_path.is_file() or provision.read_json(state_path) != state:
        raise ValueError(f"Existing partial image has no matching build record: {partial}")

    table = partition_table(partial, size, data_size)
    fs_uuid = table["id"].lower()
    boot, loader = boot_files(work, fs_uuid, ISO_PATH, args.cache / ISO_PATH)
    esp, payload = table["partitions"]
    with image_partition(partial, work / "esp", esp,
                         format_command=("mkfs.vfat", "-F", "32", "-n", "NOMAD_EFI"), filesystem="vfat") as root:
        destination = root / EFI_PATH
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(loader, destination)
        if provision.digest(destination) != provision.digest(loader):
            raise ValueError("EFI loader differs after writing the FAT partition.")
        print(f"Verified EFI loader /{EFI_PATH}", flush=True)

    options = ("mkfs.ext4", "-q", "-m", "0", "-N", "160000", "-J", "size=128",
               "-E", "nodiscard,lazy_itable_init=0,lazy_journal_init=0", "-L", "NOMAD_DATA", "-U", fs_uuid)
    with image_partition(partial, work / "data", payload, format_command=options, filesystem="ext4") as root:
        if output("findmnt", "-n", "-o", "UUID", "--mountpoint", root) != fs_uuid:
            raise ValueError("Payload filesystem UUID differs from the boot configuration.")
        (root / "boot").mkdir(exist_ok=True)
        (root / "boot" / f"{fs_uuid}.iso").unlink(missing_ok=True)
        shutil.copytree(boot, root / "boot", symlinks=True, dirs_exist_ok=True)
        for path in RUNTIME_FILES:
            destination = root / "builder" / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / path, destination)
        shutil.copyfile(lock_path, root / "nomad.lock.json")
        shutil.copyfile(manifest_path, root / "cache-manifest.json")
        derived = root / "derived/world.pmtiles"
        provision.copy_verified(world, derived, {"bytes": world.stat().st_size, "sha256": catalog["world_sha256"]})
        write_json(root / "content-catalog.json", catalog)
        copies = {name: Path("/") / name for name in files}
        provision.stage_files(SimpleNamespace(payload=args.cache), root / "payload", files, copies)

        staged = SimpleNamespace(lock=root / "nomad.lock.json", manifest=root / "cache-manifest.json",
                                 payload=root / "payload", world=derived)
        assembled_files, _, assembled_inventory, assembled_catalog = provision.payload(staged)
        if (assembled_files, assembled_inventory, assembled_catalog) != (files, inventory, catalog):
            raise ValueError("The assembled image inventory differs from the verified input.")
        reconcile(lock, list(upstream.iter_artifacts(lock)), staged.payload)
        if not (root / "boot" / f"{fs_uuid}.iso").samefile(staged.payload / ISO_PATH):
            raise ValueError("The casper ISO scan path differs from the locked Ubuntu ISO.")
        largest = max(files, key=lambda name: files[name]["bytes"])
        print(f"Largest assembled file /payload/{largest}, {files[largest]['bytes']:,} bytes", flush=True)
        for model, digest in inventory["models"].items():
            print(f"Verified Ollama tag {model} sha256:{digest}", flush=True)

    print(f"Calculating SHA-256 for the {size:,}-byte raw image", flush=True)
    checksum = provision.digest(partial)
    receipt = {
        "path": str(image), "bytes": size, "sha256": checksum,
        "partition_table": table, "efi_boot_path": "/" + EFI_PATH.as_posix(),
        "secure_boot": "off", "payload_files": len(files), "payload_bytes": logical_bytes,
        "cache_manifest_sha256": inventory["manifest_sha256"], "lock_sha256": inventory["lock_sha256"],
        "content_catalog_sha256": provision.fingerprint(catalog),
        "models": inventory["models"], "largest_payload_file": {"path": f"/payload/{largest}", **files[largest]},
        "peak_internal_target_planning_bytes": inventory["peak_target_planning_bytes"],
        "compact_only_peak_planning_bytes": content.space(catalog, {"groups": ["wikipedia"], "wikipedia": "all-mini"}),
    }
    partial.replace(image)
    state_path.unlink()
    provision.atomic_text(image.with_suffix(".img.sha256"), f"{checksum}  {image.name}\n")
    write_json(image.with_suffix(".image.json"), receipt)
    report = capacity(lock, args, files, cache_complete=True, catalog=catalog)
    report["minimum_external_drive_actual_bytes"] = size
    report["internal_target"]["compact_only_peak_planning_bytes"] = receipt["compact_only_peak_planning_bytes"]
    for physical_volume in report["physical_volumes"].values():
        allocation = physical_volume["allocations"].get("final_image")
        if allocation:
            allocation["actual_required_bytes"] = size
            allocation["planning_bytes"] = size
            physical_volume["planning_bytes_if_concurrent"] = sum(
                item["planning_bytes"] for item in physical_volume["allocations"].values()
            )
    write_json(args.output / "capacity.json", report)
    print(f"Built {image}\nSHA-256 {checksum}")
    print(f"Minimum external-drive capacity {size:,} bytes")
    print(f"Default internal target planning requirement {inventory['peak_target_planning_bytes']:,} bytes")


def build(args, lock_path):
    if os.geteuid():
        raise ValueError("build requires WSL root for mounting partitions inside the output image file. "
                         "Run sudo ./nomad build --workspace \"$HOME/nomad-build\" with your storage options.")
    required = ("blkid", "cpio", "findmnt", "grub-mkstandalone", "grub-script-check",
                "losetup", "mkfs.ext4", "mkfs.vfat", "mount", "sfdisk", "umount", "unmkinitramfs", "xorriso")
    missing = [name for name in required if not shutil.which(name)]
    if missing:
        raise ValueError("Missing WSL build tools: " + ", ".join(missing))
    manifest = args.output / "cache-manifest.json"
    planet = next(item for item in provision.read_json(lock_path)["artifacts"] if item["id"] == "maps:planet")
    with (args.cache / ".fetch.lock").open("a") as cache_gate, (args.output / ".build.lock").open("a") as gate:
        fcntl.flock(cache_gate, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(prefix="build-", dir=args.workspace) as directory:
            work = Path(directory)
            lock = provision.read_json(lock_path)
            if not set(content.EDITIONS).issubset(map(upstream.wikipedia_edition, lock["artifacts"])):
                raise ValueError("run prepare and fetch to include all three Wikipedia editions")
            report = provision.read_json(manifest)
            world = derive_world(args, planet, work, report["files"][upstream.IMAGE_ARCHIVE])
            inputs = SimpleNamespace(lock=lock_path, manifest=manifest, payload=args.cache, world=world)
            files, _, inventory, catalog = provision.payload(inputs)
            assemble(args, lock, files, inventory, catalog, work, world, lock_path, manifest)
