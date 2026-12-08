"""Run the published installer in an isolated UEFI virtual machine."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
from threading import Event
import time

from nomad import GIB, write_json
from provision import fingerprint


FIRMWARE = Path("/usr/share/OVMF")
HOST_IP = "192.168.247.1"
GUEST_IP = "192.168.247.2"
PRIVATE_NETWORK = """
set -eu
ip link set lo up
ip tuntap add dev nomad-vm mode tap
ip address add "$1/24" dev nomad-vm
ip link set nomad-vm up
dnsmasq --conf-file=/dev/null --interface=nomad-vm --bind-interfaces \
  --port=0 --dhcp-range="$2,$2,255.255.255.0,1h" --dhcp-option=3 \
  --dhcp-option=6 --dhcp-leasefile=dhcp.leases --pid-file= --keep-in-foreground &
dhcp=$!
trap 'kill "$dhcp" 2>/dev/null || true' EXIT
shift 2
"$@"
"""


def image_identity(output, lock_path):
    image = output / "nomad-installer.img"
    receipt = json.loads((output / "nomad-installer.image.json").read_text())
    checksum = image.with_suffix(".img.sha256").read_text().strip()
    expected = receipt["sha256"]
    lock_digest = fingerprint(json.loads(lock_path.read_text()))
    size = image.stat().st_size
    if (not re.fullmatch(r"[0-9a-f]{64}", expected)
            or checksum != f"{expected}  {image.name}" or size != receipt["bytes"]
            or lock_digest != receipt["lock_sha256"]):
        raise ValueError("the image, checksum sidecar, build receipt and dependency lock must agree")
    return image, expected, receipt["peak_internal_target_planning_bytes"]


def check_hash(image, expected, cancelled):
    print(f"Verifying image SHA-256 {expected}", flush=True)
    digest = hashlib.sha256()
    with image.open("rb") as stream:
        while chunk := stream.read(4 * 1024**2):
            if cancelled.is_set():
                return
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError("published image failed SHA-256 verification")
    print(f"Verified image SHA-256 {expected}", flush=True)


def verify(args, lock_path):
    work = args.workspace / "verify"
    work.mkdir(mode=0o700, exist_ok=True)
    with (work / "run.lock").open("a") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run_vm(args, lock_path, work)


def run_vm(args, lock_path, work):
    target = work / "target.raw"
    variables = work / "OVMF_VARS.fd"
    receipt = work / "vm.json"
    install = args.verify_phase == "install"
    code = FIRMWARE / "OVMF_CODE_4M.fd"
    if not code.is_file() or not all(shutil.which(name) for name in ("qemu-system-x86_64", "dnsmasq")):
        raise ValueError("install the WSL packages qemu-system-x86, ovmf and dnsmasq-base")
    if not Path("/dev/net/tun").exists():
        raise ValueError("the WSL kernel must expose /dev/net/tun for the isolated private network")
    if install:
        image, digest, peak = image_identity(args.output, lock_path)
        target_size = args.verify_target_bytes
        if target_size is None:
            target_size = ((peak + GIB - 1) // GIB) * GIB
        if target_size <= 0 or target_size % 512:
            raise ValueError("--verify-target-bytes must be a positive multiple of 512 bytes")
        if target.exists():
            raise ValueError(f"{target} already exists. Use the boot phase after installer shutdown "
                             "or select a fresh workspace for another install.")
        needed = min(peak, target_size) + 8 * GIB
        for volume in (work, args.wsl_volume):
            if shutil.disk_usage(volume).free < needed:
                raise ValueError(f"{volume} needs {needed:,} free bytes for the VM")
        shutil.copyfile(FIRMWARE / "OVMF_VARS_4M.fd", variables)
        with target.open("xb") as stream:
            stream.truncate(target_size)
    else:
        if args.verify_target_bytes is not None:
            raise ValueError("--verify-target-bytes applies to the install phase")
        session = json.loads(receipt.read_text())
        target_size = session["target_bytes"]
        if target.stat().st_size != target_size or not target.stat().st_blocks:
            raise ValueError("VM target is empty or has an unexpected size")
        print(f"VM installation source SHA-256 {session['image_sha256']}", flush=True)
    for name in ("display.sock", "control.sock"):
        (work / name).unlink(missing_ok=True)
    acceleration = "kvm:tcg" if os.access("/dev/kvm", os.R_OK | os.W_OK) else "tcg"
    command = [
        "unshare", "--net", "--", "bash", "-c", PRIVATE_NETWORK, "nomad-private-network",
        HOST_IP, GUEST_IP, "qemu-system-x86_64",
        "-machine", f"q35,accel={acceleration}", "-cpu", "max", "-smp", "8", "-m", "16384",
        "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
        "-drive", "if=pflash,format=raw,file=OVMF_VARS.fd",
        "-drive", "if=none,id=target,format=raw,file=target.raw,discard=ignore",
        "-device", "virtio-blk-pci,drive=target,serial=NOMAD-VM-TARGET,bootindex=2",
        "-nic", "tap,model=virtio-net-pci,ifname=nomad-vm,script=no,downscript=no",
        "-display", "none", "-audio", "none", "-vnc", "unix:display.sock",
        "-qmp", "unix:control.sock,server=on,wait=off",
        "-serial", f"file:{args.verify_phase}-serial.log",
        "-pidfile", "qemu.pid",
    ]
    if install:
        escaped_image = str(image).replace(",", ",,")
        command += [
            "-no-reboot", "-device", "qemu-xhci,id=usb",
            "-drive", f"if=none,id=media,format=raw,snapshot=on,file={escaped_image}",
            "-device", "usb-storage,bus=usb.0,drive=media,removable=on,bootindex=1",
        ]
    print(f"VM console {work / 'display.sock'} (VNC over Unix socket)", flush=True)
    print(f"VM control {work / 'control.sock'}", flush=True)
    print(f"{'Installer attached' if install else 'Internal disk only'}; "
          f"target {target_size:,} bytes; isolated client {HOST_IP}; guest {GUEST_IP}", flush=True)
    print(f"Run the test browser inside the VM network using its PID in {work / 'qemu.pid'}", flush=True)
    cancelled = Event()
    with ThreadPoolExecutor(max_workers=1) as executor:
        hash_check = executor.submit(check_hash, image, digest, cancelled) if install else None
        try:
            run_qemu(command, work, target, args.verify_phase, hash_check)
        finally:
            cancelled.set()
    if install:
        write_json(receipt, {"image_sha256": digest, "target_bytes": target_size})


def run_qemu(command, work, target, phase, hash_check):
    with (work / "host-disk-bytes.tsv").open("a") as usage:
        with subprocess.Popen(command, cwd=work, start_new_session=True) as vm:
            try:
                while True:
                    try:
                        status = vm.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        status = None
                    print(f"{time.time():.0f}\t{phase}\t{target.stat().st_blocks * 512}",
                          file=usage, flush=True)
                    if hash_check and hash_check.done():
                        hash_check.result()
                    if status is not None:
                        break
            finally:
                if vm.poll() is None:
                    os.killpg(vm.pid, signal.SIGTERM)
    if status:
        raise subprocess.CalledProcessError(status, "offline QEMU session")
    print(f"VM stopped. Host allocation {target.stat().st_blocks * 512:,} bytes", flush=True)
    if hash_check:
        hash_check.result()
