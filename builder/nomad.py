"""Entry point for the offline NOMAD installer builder."""

import argparse
import fcntl
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tempfile

import upstream

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "nomad.lock.json"
TARGET_BYTES = 1_000_000_000_000
GIB = 1024**3
DEFAULT_BASE = Path("/mnt/c/Users/Joe/NOMAD")


def write_json(path, contents):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(contents, stream, indent=2)
        stream.write("\n")
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def volume(path):
    windows_drive = re.match(r"^/mnt/([a-z])(?:/|$)", str(path))
    return windows_drive[1].upper() + ":" if windows_drive else None


def capacity(lock, args):
    groups = {}
    sizes_unknown = []
    for item in upstream.iter_artifacts(lock):
        category = item["id"].split(":", 1)[0]
        if category == "zim" and "wikipedia" in item.get("memberships", []):
            category = "wikipedia"
        groups[category] = groups.get(category, 0) + (item["bytes"] or 0)
        if item["bytes"] is None:
            sizes_unknown.append(item["id"])
    groups["models"] = groups.pop("ollama", 0) + groups.pop("ollama-blob", 0)
    known_cache = sum(groups.values())
    images = [item for item in lock["artifacts"] if item.get("import_method") == "docker-load"]
    registry_layers = {layer["digest"]: layer["size"] for image in images for layer in image["layers"]}
    compressed_images = sum(image["compressed_registry_bytes"] for image in images)
    # Direct-copy content is a lower bound. Add explicit planning allowances
    # until the later tasks can measure expansion, staging and filesystem overhead.
    internal_floor = sum(groups.get(key, 0) for key in ("zim", "wikipedia", "kolibri", "models", "maps"))
    docker_exports = 3 * compressed_images
    cache_estimate = known_cache + docker_exports
    image_estimate = math.ceil(cache_estimate * 1.02) + GIB
    target_estimate = internal_floor + 2 * docker_exports + 10 * groups.get("openfda", 0) + 40 * GIB
    wsl_backing = volume(args.wsl_volume)
    placements = [
        ("cache", args.cache, known_cache, cache_estimate, volume(args.cache) or wsl_backing),
        ("temporary_workspace", args.workspace, 0, 8 * GIB, wsl_backing),
        ("final_image", args.output / "nomad-installer.img", known_cache, image_estimate,
         volume(args.output) or wsl_backing),
        ("vm_disk", args.workspace / "verify", internal_floor, target_estimate + 8 * GIB, wsl_backing),
    ]
    volumes = {}
    for purpose, path, lower_bound, estimate, physical_volume in placements:
        label = physical_volume or "WSL backing volume (unresolved)"
        record = volumes.setdefault(label, {
            "lower_bound_bytes_if_concurrent": 0, "planning_bytes_if_concurrent": 0,
            "allocations": {},
        })
        record["lower_bound_bytes_if_concurrent"] += lower_bound
        record["planning_bytes_if_concurrent"] += estimate
        record["allocations"][purpose] = {
            "path": str(path), "lower_bound_bytes": lower_bound,
            "planning_bytes": estimate, "actual_required_bytes": None,
        }
        if physical_volume:
            record["physical_free_bytes_observed"] = shutil.disk_usage(
                Path("/mnt") / physical_volume[0].lower()).free
    return {
        "selection_ready": lock["ready"],
        "known_cache_bytes_by_group": groups,
        "known_cache_bytes": known_cache,
        "registry_compressed_bytes_before_layer_deduplication": compressed_images,
        "registry_unique_compressed_layer_and_config_bytes": sum(registry_layers.values()),
        "unknown_cache_artifact_sizes": sizes_unknown,
        "unresolved_requirements": [blocker["id"] for blocker in lock["blockers"]],
        "physical_volumes": volumes,
        "wsl_virtual_filesystem_free_bytes": shutil.disk_usage(args.workspace).free,
        "minimum_external_drive_lower_bound_bytes": known_cache,
        "external_drive_planning_bytes": image_estimate,
        "minimum_external_drive_actual_bytes": None,
        "internal_target": {
            "nominal_bytes": TARGET_BYTES,
            "peak_lower_bound_bytes": internal_floor,
            "peak_planning_bytes": target_estimate,
            "peak_actual_bytes": None,
            "planning_headroom_bytes_against_nominal": TARGET_BYTES - target_estimate,
            "comparison": (
                "known lower bound exceeds 1 TB" if internal_floor > TARGET_BYTES
                else "planning estimate exceeds 1 TB" if target_estimate > TARGET_BYTES
                else "planning estimate fits 1 TB" if lock["ready"]
                else "undetermined while dependencies remain unresolved"
            ),
        },
        "planning_assumptions": [
            "Docker exports use three times their compressed registry size before layer deduplication.",
            "The final image adds 2% plus 1 GiB for partitions, filesystems and derived map assets.",
            "The target stages Docker archives and reserves an equal amount for loaded images.",
            "The target reserves ten times the openFDA ZIP size for staging, expansion and indexing.",
            "The target reserves 40 GiB for Ubuntu, local packages and free-space margin.",
            "The WSL temporary workspace and VM overhead each reserve 8 GiB.",
        ],
    }


def save_snapshots(lock, workspace, cache):
    for entry in lock["artifacts"]:
        snapshot = entry.pop("prepare_snapshot", None)
        if snapshot is None:
            continue
        target = cache / entry["destination"]
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            shutil.copyfile(workspace / snapshot, temporary)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "fetch", "build", "verify"))
    parser.add_argument("--cache", type=Path, default=DEFAULT_BASE / "cache")
    parser.add_argument("--output", type=Path, default=DEFAULT_BASE / "output")
    parser.add_argument("--workspace", type=Path, default=Path.home() / "nomad-build")
    parser.add_argument("--wsl-volume", type=Path, default=Path("/mnt/c"))
    parser.add_argument("--iso", type=Path, help="local Ubuntu 26.04.1 Desktop amd64 ISO")
    args = parser.parse_args()
    if args.action != "prepare":
        print(f"{args.action} is scheduled for a later task", file=sys.stderr)
        return 2

    for key in ("cache", "output", "workspace", "wsl_volume"):
        setattr(args, key, getattr(args, key).expanduser().resolve())
    if volume(args.workspace):
        parser.error("--workspace must be on the Linux filesystem")
    iso = args.iso or args.cache / "ubuntu" / upstream.ISO
    try:
        args.workspace.mkdir(parents=True, exist_ok=True)
        args.output.mkdir(parents=True, exist_ok=True)
        print(f"Cache directory {args.cache}", flush=True)
        print(f"Output directory {args.output}", flush=True)
        with (args.workspace / ".prepare.lock").open("a") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX)
            lock = json.loads(LOCK.read_text()) if LOCK.is_file() else None
            if not lock or not lock["ready"]:
                with tempfile.TemporaryDirectory(prefix="prepare-", dir=args.workspace) as temp:
                    lock = upstream.resolve(iso, Path(temp))
                    save_snapshots(lock, Path(temp), args.cache)
                write_json(LOCK, lock)
            report = args.output / "capacity.json"
            write_json(report, capacity(lock, args))
            print(f"Dependency lock {LOCK}")
            print(f"Capacity estimate {report}")
            for blocker in lock["blockers"]:
                print(f"{blocker['id']}: {blocker['error']}", file=sys.stderr)
            return 0 if lock["ready"] else 1
    except (OSError, ValueError) as error:
        print(f"prepare: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
