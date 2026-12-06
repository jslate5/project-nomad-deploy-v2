"""Confirm the offline Ubuntu target in the live session and stage NOMAD."""

import getpass
import json
import os
from pathlib import Path
import re
import subprocess
import sys

MEDIA = Path("/media/nomad")
TARGET = Path("/target")
CONFIG = Path("/autoinstall.yaml")
CONFIRMED = Path("/run/nomad-target-confirmed")


def output(*command, **kwargs):
    return subprocess.check_output(command, text=True, **kwargs).strip()


def media_disk():
    partition = output("findmnt", "-n", "-o", "SOURCE", "--mountpoint", str(MEDIA))
    # findmnt can append a subdirectory to the source of a bind mount.
    partition = partition.split("[", 1)[0]
    fs_uuid = next(word.removeprefix("nomad.media=") for word in
                   Path("/proc/cmdline").read_text().split() if word.startswith("nomad.media="))
    iso_loop = output("findmnt", "-n", "-o", "SOURCE", "--mountpoint", "/cdrom")
    backing_device = output("losetup", "-ln", "-O", "BACK-MAJ:MIN", iso_loop)
    if (output("lsblk", "-dn", "-o", "UUID", partition) != fs_uuid
            or output("lsblk", "-dn", "-o", "MAJ:MIN", partition) != backing_device):
        raise ValueError("The NOMAD payload and booted Ubuntu ISO must be on the same installer disk.")
    parent = output("lsblk", "-dn", "-o", "PKNAME", partition)
    if not parent:
        raise ValueError("Could not identify the physical NOMAD installer disk.")
    return f"/dev/{parent}"


def internal_disks(boot_disk):
    devices = json.loads(output(
        "lsblk", "--json", "--bytes", "--nodeps",
        "--output", "PATH,TYPE,SIZE,MODEL,SERIAL,TRAN,RM,HOTPLUG,RO",
    ))["blockdevices"]
    return {
        disk["path"]: disk for disk in devices
        if disk["type"] == "disk" and disk["path"] != boot_disk
        and not (disk["rm"] or disk["hotplug"] or disk["ro"] or disk["tran"] == "usb")
        and disk["size"] and disk["size"] > 0
    }


def prompt(label, pattern):
    while True:
        value = input(label).strip()
        if re.fullmatch(pattern, value):
            return value
        print("Enter a valid value.")


def confirm_disk(boot_disk, required):
    disks = internal_disks(boot_disk)
    print(f"Installer disk excluded: {boot_disk}")
    print(f"Minimum internal disk capacity: {required:,} bytes")
    for path, disk in disks.items():
        capacity = disk["size"]
        reason = " (too small)" if capacity < required else ""
        print(f"  {path}  {disk['model'] or 'Unknown model'}  {disk['serial'] or ''}  "
              f"{capacity:,} bytes{reason}")
    if not any(disk["size"] >= required for disk in disks.values()):
        raise ValueError("No eligible internal disk meets the required capacity.")
    path = input("Enter the internal disk path to erase, or press Enter to cancel: ").strip()
    disk = disks.get(path)
    if not disk or disk["size"] < required:
        raise ValueError("No eligible disk selected. Installation stopped before partitioning.")
    if input(f"Erase all data on {path}? Type ERASE {path} to confirm: ") != f"ERASE {path}":
        raise ValueError("Disk erasure was cancelled.")
    return path, disk


def identity():
    full_name = prompt("Your name: ", r"[^:\x00-\x1f]{1,100}")
    username = prompt("Ubuntu username (lowercase): ", r"[a-z][a-z0-9_-]{0,30}")
    hostname = prompt("Computer name: ", r"[a-zA-Z][a-zA-Z0-9-]{0,61}(?<!-)")
    while True:
        password = getpass.getpass("Ubuntu password: ")
        if password and password == getpass.getpass("Confirm password: "):
            break
        print("Enter matching, nonempty passwords.")
    return {
        "realname": full_name,
        "username": username,
        "hostname": hostname.lower(),
        "password": output("openssl", "passwd", "-6", "-stdin", input=password + "\n"),
    }


def storage(path):
    match = {"path": path}
    properties = output("udevadm", "info", "--query=property", "--name", path).splitlines()
    serial = next((line.removeprefix("ID_SERIAL=") for line in properties if line.startswith("ID_SERIAL=")), "")
    if serial:
        # Subiquity matches the udev serial using glob syntax.
        glob_escape = {"*": "[*]", "?": "[?]", "[": "[[]"}
        match["serial"] = "".join(glob_escape.get(char, char) for char in serial)
    return {"swap": {"size": 0}, "config": [
        {"id": "system", "type": "disk", "match": match, "ptable": "gpt",
         "wipe": "superblock-recursive", "preserve": False, "grub_device": False},
        {"id": "esp", "type": "partition", "device": "system", "number": 1,
         "size": 1024**3, "flag": "boot", "grub_device": True, "preserve": False},
        {"id": "root", "type": "partition", "device": "system", "number": 2,
         "size": -1, "preserve": False},
        {"id": "efi-fs", "type": "format", "volume": "esp", "fstype": "fat32"},
        {"id": "root-fs", "type": "format", "volume": "root", "fstype": "ext4"},
        {"id": "mount-root", "type": "mount", "device": "root-fs", "path": "/"},
        {"id": "mount-esp", "type": "mount", "device": "efi-fs", "path": "/boot/efi"},
    ]}


def configure():
    subprocess.run(["chvt", "9"], check=True)
    print("\nProject NOMAD offline installation\n", flush=True)
    if not Path("/sys/firmware/efi").is_dir():
        raise ValueError("Boot the installer in UEFI mode.")
    boot_disk = media_disk()
    subprocess.run(["mount", "-o", "remount,bind,ro", str(MEDIA)], check=True)
    required = json.loads((MEDIA / "installer.json").read_text())["peak_internal_target_planning_bytes"]
    path, disk = confirm_disk(boot_disk, required)
    login = identity()
    if media_disk() != boot_disk or internal_disks(boot_disk).get(path) != disk:
        raise ValueError("The boot media or selected disk changed during confirmation.")
    config = json.loads(CONFIG.read_text())
    config.update(identity=login, storage=storage(path))
    temporary = CONFIG.with_suffix(".new")
    # The live configuration contains the installed user's password hash.
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
        json.dump(config, stream)
    temporary.replace(CONFIG)
    CONFIRMED.write_text(path + "\n")
    print("Ubuntu will install and copy the complete NOMAD payload. Leave the installer attached until shutdown.",
          flush=True)


def stage():
    boot_disk = media_disk()
    efi = output("findmnt", "-n", "-o", "SOURCE", "--mountpoint", str(TARGET / "boot/efi"))
    root = output("findmnt", "-n", "-o", "SOURCE", "--mountpoint", str(TARGET))
    selected = CONFIRMED.read_text().strip()
    if selected == boot_disk or any(f"/dev/{output('lsblk', '-dn', '-o', 'PKNAME', part)}" != selected
                                    for part in (efi, root)):
        raise ValueError("Ubuntu root and EFI must be on the confirmed internal disk.")
    efi_dir = TARGET / "boot/efi/EFI/ubuntu"
    if not any((efi_dir / name).is_file() for name in ("shimx64.efi", "grubx64.efi")):
        raise ValueError("Ubuntu's EFI boot files are missing on the target.")
    subprocess.run([
        "python3", str(MEDIA / "builder/provision.py"), "stage",
        "--lock", str(MEDIA / "nomad.lock.json"),
        "--payload", str(MEDIA / "payload"),
        "--manifest", str(MEDIA / "cache-manifest.json"),
        "--world", str(MEDIA / "derived/world.pmtiles"),
        "--target", str(TARGET),
    ], check=True)
    Path("/run/nomad-payload-staged").write_text("staged\n")
    print("NOMAD payload staged. Remove the installer after shutdown, then boot from the internal disk.",
          flush=True)


def failed():
    subprocess.run(["chvt", "9"], check=True)
    print("Installation stopped. Keep the installer attached. Review /var/log/installer in the live session.",
          flush=True)


if __name__ == "__main__":
    try:
        {"configure": configure, "stage": stage, "failed": failed}[sys.argv[1]]()
    except (ValueError, OSError, subprocess.CalledProcessError, EOFError, KeyboardInterrupt, StopIteration) as error:
        print(f"NOMAD installation stopped: {error or 'input cancelled'}", file=sys.stderr, flush=True)
        sys.exit(1)
