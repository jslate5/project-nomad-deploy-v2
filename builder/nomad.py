"""Entry point for the offline NOMAD installer builder."""

import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import upstream

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "nomad.lock.json"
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


def capacity(lock, args, verified=None, cache_complete=False, *, catalog=None):
    import content
    from provision import content_catalog, transfer_plan

    verified = verified or {}
    groups, actual_groups, sizes = {}, {}, {}
    entries = list(upstream.iter_artifacts(lock))
    sizes_unknown = []
    for item in entries:
        category = item["id"].split(":", 1)[0]
        if category == "zim" and "wikipedia" in item.get("memberships", []):
            category = "wikipedia"
        if category == "image":
            continue
        record = verified.get(item["destination"])
        size = record["bytes"] if record else item["bytes"]
        sizes[item["destination"]] = size or 0
        groups[category] = groups.get(category, 0) + (size or 0)
        if record:
            actual_groups[category] = actual_groups.get(category, 0) + size
        if size is None:
            sizes_unknown.append(item["id"])
    groups["models"] = groups.pop("ollama", 0) + groups.pop("ollama-blob", 0)
    actual_groups["models"] = actual_groups.pop("ollama", 0) + actual_groups.pop("ollama-blob", 0)
    image_record = verified.get(upstream.IMAGE_ARCHIVE)
    if image_record:
        groups["image"] = actual_groups["image"] = image_record["bytes"]
    known_cache = sum(groups.values())
    images = [item for item in lock["artifacts"] if item.get("import_method") == "docker-load"]
    registry_layers = {layer["digest"]: layer["size"] for image in images for layer in image["layers"]}
    compressed_images = sum(image["compressed_registry_bytes"] for image in images)
    docker_exports = image_record["bytes"] if image_record else 3 * compressed_images
    if not image_record:
        sizes_unknown += [item["id"] for item in images]
    cache_estimate = known_cache if image_record else known_cache + docker_exports
    image_estimate = math.ceil(cache_estimate * 1.02) + GIB
    if catalog is None:
        sizes[upstream.IMAGE_ARCHIVE] = docker_exports
        _, transfer_groups = transfer_plan(entries)
        catalog = content_catalog(sizes, transfer_groups, images, 32 * 1024**2)
    default = content.default_selection()
    internal_floor = sum(catalog["staged_bytes"][group] for group in content.chosen_groups(default))
    target_estimate = content.space(catalog, default)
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
            "planning_bytes": estimate,
            "actual_required_bytes": known_cache if purpose == "cache" and cache_complete else None,
        }
        if physical_volume:
            record["physical_free_bytes_observed"] = shutil.disk_usage(
                Path("/mnt") / physical_volume[0].lower()).free
    return {
        "selection_ready": lock["ready"],
        "cache_complete": cache_complete,
        "verified_cache_bytes_by_group": actual_groups,
        "verified_cache_bytes": sum(actual_groups.values()),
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
            "default_staged_planning_bytes": internal_floor,
            "peak_planning_bytes": target_estimate,
            "peak_actual_bytes": None,
            "staged_bytes_by_group": catalog["staged_bytes"],
        },
        "planning_assumptions": [
            "Docker exports use three times their compressed registry size before layer deduplication.",
            "The final image adds 2% plus 1 GiB for partitions, filesystems and derived map assets.",
            "The target stages the existing Docker archive and reserves three times the unique compressed image bytes for expansion.",
            "The target reserves ten times the openFDA ZIP size for staging, expansion and indexing.",
            "The target reserves 40 GiB for Ubuntu and free-space margin, including space for the EFI partition.",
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
    parser.add_argument("--verify-phase", choices=("install", "boot"), default="install",
                        help="start the offline installer or boot its internal disk")
    parser.add_argument("--verify-target-bytes", type=int, help="capacity of a new disposable VM disk in bytes")
    args = parser.parse_args()

    for key in ("cache", "output", "workspace", "wsl_volume"):
        setattr(args, key, getattr(args, key).expanduser().resolve())
    if volume(args.workspace):
        parser.error("--workspace must be on the Linux filesystem")
    iso = args.iso or args.cache / "ubuntu" / upstream.ISO
    try:
        if args.action in ("build", "verify") and os.geteuid():
            # Resolve storage as the invoking user before sudo changes HOME.
            command = ["sudo", "--", str(ROOT / "nomad"), args.action,
                       "--cache", str(args.cache), "--output", str(args.output),
                       "--workspace", str(args.workspace), "--wsl-volume", str(args.wsl_volume),
                       "--verify-phase", args.verify_phase]
            if args.verify_target_bytes is not None:
                command += ["--verify-target-bytes", str(args.verify_target_bytes)]
            os.execvp("sudo", command)
        args.workspace.mkdir(parents=True, exist_ok=True)
        args.output.mkdir(parents=True, exist_ok=True)
        print(f"Cache directory {args.cache}", flush=True)
        print(f"Output directory {args.output}", flush=True)
        if args.action == "verify":
            from verify import verify

            verify(args, LOCK)
            return 0
        if args.action == "build":
            from build import build

            build(args, LOCK)
            return 0
        if args.action == "fetch":
            from fetch import fetch

            lock = json.loads(LOCK.read_text()) if LOCK.is_file() else None
            args.cache.mkdir(parents=True, exist_ok=True)
            with (args.cache / ".fetch.lock").open("a") as gate:
                fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                verified, complete = fetch(lock, args, write_json)
                result = capacity(lock, args, verified, complete)
                report = args.output / "capacity.json"
                write_json(report, result)
                groups = result["verified_cache_bytes_by_group"]
                labels = {
                    "Wikipedia": ("wikipedia",), "Maps": ("maps",), "Courses": ("kolibri",),
                    "Curated archives": ("zim",), "Models": ("models",), "Drug data": ("openfda",),
                }
                for label, keys in labels.items():
                    print(f"{label}: {sum(groups.get(key, 0) for key in keys):,} bytes")
                assigned = {key for keys in labels.values() for key in keys}
                platform = sum(size for key, size in groups.items() if key not in assigned)
                print(f"Platform dependencies: {platform:,} bytes")
                print(f"Capacity estimate {report}")
                return 0 if complete else 1
        with (args.workspace / ".prepare.lock").open("a") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX)
            lock = json.loads(LOCK.read_text()) if LOCK.is_file() else None
            if not lock or not lock["ready"]:
                with tempfile.TemporaryDirectory(prefix="prepare-", dir=args.workspace) as temp:
                    lock = upstream.resolve(iso, Path(temp))
                    save_snapshots(lock, Path(temp), args.cache)
                write_json(LOCK, lock)
            elif upstream.extend_wikipedia(lock, args.cache):
                write_json(LOCK, lock)
            report = args.output / "capacity.json"
            write_json(report, capacity(lock, args))
            print(f"Dependency lock {LOCK}")
            print(f"Capacity estimate {report}")
            for blocker in lock["blockers"]:
                print(f"{blocker['id']}: {blocker['error']}", file=sys.stderr)
            return 0 if lock["ready"] else 1
    except (ImportError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"{args.action}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
