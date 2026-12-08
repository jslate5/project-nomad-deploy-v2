"""Stage the verified NOMAD media in an installed Ubuntu target and activate it on boot."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

import content
import upstream
from nomad import GIB, write_json

HERE = Path(__file__).resolve().parent
BASE = Path("/opt/project-nomad")
STATE = BASE / "offline"
ARCHIVE = STATE / Path(upstream.IMAGE_ARCHIVE).name
UNIT = "nomad-provision.service"
KOLIBRI_EXPORT = STATE / "KOLIBRI_DATA"
MANIFESTS = ("kiwix-categories", "maps", "wikipedia")
ADMIN = f"ghcr.io/crosstalk-solutions/project-nomad:{upstream.RELEASE}"
COMPOSE = ["docker", "compose", "--project-directory", str(BASE), "--file", str(BASE / "compose.yml")]
HTTP = build_opener(ProxyHandler({}))
PATCHES = {
    "commands/queue/work.js": {
        f"await {name}.{method}();": "" for name, method in (
            ("CheckUpdateJob", "scheduleNightly"), ("CheckServiceUpdatesJob", "scheduleNightly"),
            ("AutoUpdateJob", "schedule"), ("AppAutoUpdateJob", "schedule"),
            ("ContentAutoUpdateJob", "schedule"),
        )
    },
    "app/services/collection_manifest_service.js": {
        "const response = await axios.get(SPEC_URLS[type], { timeout: 15000 });":
            "return false;",
        r"const name = filename.replace(/\.pmtiles$/, '');":
            r"const name = filename.replace(/\.pmtiles$/, '');"
            r" const planet = name.match(/^planet_(\d{4}-\d{2}-\d{2})$/);"
            " if (planet) return { resource_id: 'planet', version: planet[1] };",
    },
    "app/services/zim_service.js": {
        "const response = await axios.get(WIKIPEDIA_OPTIONS_URL);":
            "const { default: Manifest } = await import('#models/collection_manifest');"
            " const manifest = await Manifest.find('wikipedia');"
            " const response = { data: manifest?.spec_data ?? JSON.parse(await (await import('node:fs/promises'))"
            ".readFile('/offline/wikipedia.json', 'utf8')) };",
    },
    "app/jobs/ingest_drug_data_job.js": {
        f"recordsSkipped += {batch}.length;\n{' ' * 36}callback();":
            "callback(upsertErr instanceof Error ? upsertErr : new Error(msg));"
        for batch in ("currentBatch", "remainingBatch")
    },
    "app/controllers/ollama_controller.js": {
        "async installedModels({}) {\n        const models = await this.ollamaService.getModels();":
            "async installedModels({ request }) {\n"
            "        const models = await this.ollamaService.getModels(request.input('include_embeddings') === 'true');",
    },
    "app/services/ollama_service.js": {
        "const models = response.data.models;":
            "const models = response.data.models.sort((a, b) => "
            "Number(b.name === process.env.NOMAD_CPU_DEFAULT) - "
            "Number(a.name === process.env.NOMAD_CPU_DEFAULT));",
    },
}


def read_json(path):
    return json.loads(path.read_text())


def fingerprint(data):
    return upstream.sha(json.dumps(data, sort_keys=True, separators=(",", ":")).encode())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def atomic_text(path, value, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def copy_verified(source, target, expected):
    if target.is_file() and target.stat().st_size == expected["bytes"] and digest(target) == expected["sha256"]:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    checksum = hashlib.sha256()
    with source.open("rb") as incoming, partial.open("wb") as outgoing:
        while chunk := incoming.read(8 * 1024**2):
            outgoing.write(chunk)
            checksum.update(chunk)
    if partial.stat().st_size != expected["bytes"] or checksum.hexdigest() != expected["sha256"]:
        raise ValueError(f"SHA-256 or length differs from the verified payload for {source}")
    partial.replace(target)


def destination(item):
    relative = Path(item["destination"])
    storage = BASE / "storage"
    method = item.get("import_method")
    if method == "kiwix-library":
        return storage / relative
    if method == "pmtiles":
        return storage / "maps/pmtiles" / f"planet_{item['version']}.pmtiles"
    if method == "ollama-model-store":
        return storage / "ollama/models" / relative.relative_to("ollama")
    if method == "drug-label-ingest":
        return storage / "drug-data" / relative.name
    if method == "kolibri-importchannel":
        return KOLIBRI_EXPORT / relative.relative_to("kolibri")
    if relative.parts[:3] == ("kolibri", "content", "storage"):
        return storage / "kolibri-gen2" / relative.relative_to("kolibri")
    if method == "apt-local":
        return STATE / "debs" / relative.name
    if method == "extract-map-assets":
        return STATE / relative.name
    if relative.parts[:2] == ("nomad", "collections") and relative.stem in MANIFESTS:
        return STATE / relative.name
    if item["id"] == "maps:catalog":
        return STATE / "builds.json"
    if relative.as_posix() == "nomad/install/management_compose.yaml":
        return STATE / "upstream-compose.yml"
    return None


def archive_check(path, images):
    with tarfile.open(path, mode="r:") as archive:
        index = json.load(archive.extractfile("index.json"))
        manifest = json.load(archive.extractfile("manifest.json"))
        expected = {item["digest"]: item["reference"] for item in images}
        if ({entry["digest"] for entry in index["manifests"]} != expected.keys()
                or {tag for entry in manifest for tag in entry["RepoTags"]} != set(expected.values())):
            raise ValueError("image archive names or manifest digests differ from the lock")
        for item in images:
            path_for = lambda value: "blobs/sha256/" + value.removeprefix("sha256:")
            image = json.load(archive.extractfile(path_for(item["digest"])))
            config = json.load(archive.extractfile(path_for(image["config"]["digest"])))
            if (config["os"], config["architecture"]) != ("linux", "amd64"):
                raise ValueError(f"unexpected image platform for {item['reference']}")
            for layer in item["layers"]:
                if archive.getmember(path_for(layer["digest"])).size != layer["size"]:
                    raise ValueError(f"archive has an unexpected layer size for {item['reference']}")


def transfer_plan(entries):
    transfers = {
        item["destination"]: target for item in entries
        if item.get("import_method") != "docker-load" and (target := destination(item)) is not None
    }
    transfers[upstream.IMAGE_ARCHIVE] = ARCHIVE
    if len(set(transfers.values())) != len(transfers):
        raise ValueError("multiple payload entries would overwrite a target file")
    groups = {item["destination"]: content.payload_group(item) for item in entries
              if item["destination"] in transfers}
    groups[upstream.IMAGE_ARCHIVE] = "core"
    return transfers, groups


def content_catalog(sizes, groups, images, world_bytes, manifest_hash=None, world_sha256=None):
    buckets = dict.fromkeys(("core", *content.GROUPS, *content.EDITIONS), 0)
    del buckets["wikipedia"]
    for name, group in groups.items():
        buckets[group] += sizes[name]
    buckets["maps"] += world_bytes
    layers = {layer["digest"]: layer["size"] for image in images for layer in image["layers"]}
    manifests = {image["digest"]: image["manifest_bytes"] for image in images}
    return {
        "schema": 1, "manifest_sha256": manifest_hash,
        "staged_bytes": buckets, "temporary_bytes": {"drug": 9 * buckets["drug"]},
        "docker_expansion_bytes": 3 * (sum(layers.values()) + sum(manifests.values())),
        "ubuntu_and_margin_bytes": 40 * GIB, "world_sha256": world_sha256,
    }


def payload(args, selection=None, *, verbose=True):
    lock = read_json(args.lock)
    report = read_json(args.manifest)
    if not lock["ready"] or report["complete"] is not True or report["lock_sha256"] != fingerprint(lock):
        raise ValueError("the complete cache manifest must match the ready lock")
    entries = list(upstream.iter_artifacts(lock))
    images = [item for item in entries if item.get("import_method") == "docker-load"]
    files = report["files"]
    if set(files) != {item["destination"] for item in entries}:
        raise ValueError("cache manifest paths differ from the lock")
    if {item["reference"]: item["digest"] for item in images} != {
        image["reference"]: image["manifest_digest"] for image in report["images"]
        if image["archive"] == upstream.IMAGE_ARCHIVE
    }:
        raise ValueError("cache manifest image inventory differs from the lock")

    for item in entries:
        name = item["destination"]
        relative = Path(name)
        record = files[name]
        if relative.is_absolute() or ".." in relative.parts or (args.payload / relative).stat().st_size != record["bytes"]:
            raise ValueError(f"unexpected payload path or length for {name}")
        if item["bytes"] is not None and item["bytes"] != record["bytes"]:
            raise ValueError(f"cache manifest disagrees with locked length for {name}")
        checksum = item.get("digest") or ""
        if (item.get("import_method") != "docker-load" and checksum.startswith("sha256:")
                and checksum[7:] != record["sha256"]):
            raise ValueError(f"cache manifest disagrees with locked SHA-256 for {name}")
        if not re.fullmatch(r"[0-9a-f]{64}", record["sha256"]):
            raise ValueError(f"missing verified SHA-256 for {name}")

    archive_check(args.payload / upstream.IMAGE_ARCHIVE, images)
    transfers, transfer_groups = transfer_plan(entries)
    planet = next(item for item in entries if item["id"] == "maps:planet")
    manifest_hash = fingerprint(report)
    world_bytes = check_world(args.world, planet) if args.world else 32 * 1024**2
    catalog = content_catalog({name: record["bytes"] for name, record in files.items()},
                              transfer_groups, images, world_bytes, manifest_hash,
                              digest(args.world) if args.world else None)
    if selection is None:
        selection = content.default_selection()
    chosen = set(content.chosen_groups(selection))
    transfers = {name: target for name, target in transfers.items() if transfer_groups[name] in chosen}
    selected = [item for item in entries if item["destination"] in transfers
                and item.get("import_method") != "docker-load"]
    channel = next((item for item in selected if item["id"] == "kolibri:channel"), None)
    wikipedia = next((item for item in selected if upstream.wikipedia_edition(item)), None)
    world = {
        "path": str(destination(planet)), "name": destination(planet).name, "version": planet["version"],
        "url": planet["url"], "bytes": planet["bytes"], "derived": planet["derived_basemap"],
    }
    inventory = {
        "manifest_sha256": manifest_hash, "lock_sha256": report["lock_sha256"],
        "selection": selection,
        "images": {item["reference"]: item["digest"] for item in images},
        "models": {item["tag"]: item["digest"].removeprefix("sha256:") for item in selected if "tag" in item},
        "cpu_default": lock["ollama"]["cpu_default"] if "ai" in chosen else "",
        "channel": {key: channel[key] for key in ("channel_id", "version")} if channel else None,
        "course_files": channel["storage"]["objects"] if channel else {},
        "zim_count": sum(item.get("import_method") == "kiwix-library" for item in selected),
        "wikipedia": wikipedia,
        "planet": world if "maps" in chosen else None,
        "drug_parts": [item for item in selected if item.get("import_method") == "drug-label-ingest"],
        "staged_bytes": sum(files[name]["bytes"] for name in transfers),
        "peak_target_planning_bytes": content.space(catalog, selection),
    }
    if verbose:
        print(f"{len(files):,} cache files reconciled by path and length, {len(images)} pinned image manifests")
        print(f"{len(transfers):,} target input files, {inventory['staged_bytes']:,} bytes before derived map assets")
        print(f"Peak internal target planning requirement {inventory['peak_target_planning_bytes']:,} bytes", flush=True)
    return files, transfers, inventory, catalog


def check_world(path, planet):
    with path.open("rb") as stream:
        header = stream.read(127)
    derived = planet.get("derived_basemap") or planet["derived"]
    if (len(header) != 127 or header[:8] != b"PMTiles\x03" or header[101] != derived["maxzoom"]
            or struct.unpack_from("<iiii", header, 102) != (-1800000000, -850511287, 1800000000, 850511287)):
        raise ValueError(f"{path} is not a worldwide PMTiles v3 basemap at the locked zoom")
    return path.stat().st_size


def stage_files(args, root, files, transfers):
    def transfer(entry):
        name, target = entry
        if files[name]["bytes"] >= GIB:
            print(f"Staging {name} ({files[name]['bytes']:,} bytes)", flush=True)
        copy_verified(args.payload / name, root / target.relative_to("/"), files[name])

    # Keep multiple small Kolibri reads in flight across the WSL/Windows boundary.
    # A bounded queue also lets an error or interruption stop promptly.
    inputs = iter(transfers.items())
    completed = 0
    workers = 12
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(transfer, next(inputs)) for _ in range(min(workers, len(transfers)))}
        while pending:
            finished, pending = wait(pending, return_when=FIRST_COMPLETED)
            for result in finished:
                result.result()
                completed += 1
                if completed == 1 or completed % 5000 == 0 or completed == len(transfers):
                    print(f"Staged {completed:,}/{len(transfers):,} payload files", flush=True)
                entry = next(inputs, None)
                if entry is not None:
                    pending.add(pool.submit(transfer, entry))


def stage(args, files, transfers, inventory, catalog):
    root = args.target.resolve()
    if root == Path("/"):
        raise ValueError("--target must be the mounted Ubuntu installation")
    state = root / STATE.relative_to("/")
    state.mkdir(parents=True, exist_ok=True)
    state.chmod(0o700)
    with (state / "provision.lock").open("a") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt = state / "inventory.json"
        approval = state / "selection.json"
        approved = {"selection": inventory["selection"], "manifest_sha256": inventory["manifest_sha256"],
                    "catalog_sha256": fingerprint(catalog)}
        if args.approval:
            recorded = read_json(args.approval)
            if any(recorded[key] != value for key, value in approved.items()):
                raise ValueError("confirmed selection or media differs from the staging inventory")
            if recorded["disk"]["size"] < inventory["peak_target_planning_bytes"]:
                raise ValueError("the selected content exceeds the confirmed disk capacity")
            approved = recorded
        if approval.exists() and read_json(approval) != approved:
            raise ValueError("the approved content, target or media differs from the earlier staging attempt")
        if receipt.exists():
            current = read_json(receipt)
            if (current["manifest_sha256"], current.get("selection", content.default_selection())) != (
                    inventory["manifest_sha256"], inventory["selection"]):
                raise ValueError("this installation was already staged from a different selection or media")
            print(f"NOMAD payload already staged in {root}")
            return
        atomic_text(approval, json.dumps(approved) + "\n", 0o600)
        subprocess.run(["sync", "-f", approval], check=True)

        stage_files(args, root, files, transfers)

        if args.world and inventory["planet"]:
            world = root / Path(inventory["planet"]["path"]).relative_to("/")
            world = world.with_name(inventory["planet"]["derived"]["filename"])
            copy_verified(args.world, world, {"bytes": args.world.stat().st_size, "sha256": catalog["world_sha256"]})

        runtime = state / "runtime"
        runtime.mkdir(exist_ok=True)
        for path in (HERE / "provision.py", HERE / "nomad.py", HERE / "upstream.py", HERE / "content.py",
                     HERE / "target/activate.mjs", HERE / "target/http-preload.mjs"):
            shutil.copyfile(path, runtime / path.name)
        unit = root / "etc/systemd/system" / UNIT
        atomic_text(unit, (HERE / "target" / UNIT).read_text())
        enabled = unit.parent / "multi-user.target.wants" / UNIT
        enabled.parent.mkdir(exist_ok=True)
        if not enabled.is_symlink():
            enabled.symlink_to(f"../{UNIT}")
        shortcut = root / "usr/local/share/applications/nomad.desktop"
        atomic_text(shortcut, (HERE / "target/nomad.desktop").read_text())
        desktop = root / "etc/skel/Desktop/nomad.desktop"
        atomic_text(desktop, shortcut.read_text(), 0o755)
        for home in (root / "home").iterdir():
            if home.is_symlink() or not home.is_dir():
                continue
            desktop_dir = home / "Desktop"
            desktop_dir.mkdir(exist_ok=True)
            owner = home.stat()
            if os.geteuid() == 0:
                os.chown(desktop_dir, owner.st_uid, owner.st_gid)
            shortcut_path = desktop_dir / "nomad.desktop"
            atomic_text(shortcut_path, shortcut.read_text(), 0o755)
            if os.geteuid() == 0:
                os.chown(shortcut_path, owner.st_uid, owner.st_gid)
        sync_paths = [root / BASE.relative_to("/"), unit.parent, shortcut.parent]
        for path in sync_paths:
            subprocess.run(["sync", "-f", path], check=True)
        atomic_text(state / "status", "staged\n")
        write_json(receipt, inventory)
        subprocess.run(["sync", "-f", receipt], check=True)
        print(f"NOMAD payload staged in {root}; {UNIT} runs on first boot")


def run(*args, capture=False):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE if capture else None,
                          text=True).stdout


def prepare_compose(inventory):
    config = (STATE / "upstream-compose.yml").read_text()
    for old, replacement in {
        "project-nomad:latest": f"project-nomad:{upstream.RELEASE}",
        "pull_policy: always": "pull_policy: never",
        "APP_KEY=replaceme": "APP_KEY=${NOMAD_APP_KEY}",
        "URL=replaceme": "URL=http://localhost:8080",
        "DB_PASSWORD=replaceme": "DB_PASSWORD=${NOMAD_DB_PASSWORD}",
        "MYSQL_ROOT_PASSWORD=replaceme": "MYSQL_ROOT_PASSWORD=${NOMAD_DB_ROOT_PASSWORD}",
        "MYSQL_PASSWORD=replaceme": "MYSQL_PASSWORD=${NOMAD_DB_PASSWORD}",
    }.items():
        if old not in config:
            raise ValueError(f"pinned management compose missing {old}")
        config = config.replace(old, replacement)
    if "replaceme\n" in config:
        raise ValueError("unresolved settings in pinned management compose")
    env = BASE / ".env"
    if not env.exists():
        atomic_text(env, "".join(f"NOMAD_{key}={secrets.token_hex(32)}\n"
                                 for key in ("APP_KEY", "DB_PASSWORD", "DB_ROOT_PASSWORD")), 0o600)
    # Compose can read JSON as YAML. Normalize the pinned config without exposing secrets.
    services = json.loads(subprocess.check_output(
        [*COMPOSE[:-1], "-", "config", "--no-interpolate", "--format", "json"],
        input=config, text=True,
    ))
    # Initial migrations and archive reconciliation can outlast the upstream
    # health check's retry window on the installed system.
    services["services"]["admin"]["healthcheck"]["start_period"] = "10m"
    services["services"]["admin"]["environment"] += [
        f"NOMAD_CPU_DEFAULT={inventory['cpu_default']}",
        "NODE_OPTIONS=--import=/app/nomad-offline-preload.mjs",
        "INTERNET_STATUS_TEST_URL=http://127.0.0.1:1",
    ]
    services["services"]["admin"]["volumes"] += [
        {"type": "bind", "source": str(source), "target": target, "read_only": True}
        for source, target in [
            *((STATE / name, f"/offline/{name}") for name in (
                "inventory.json", "kiwix-categories.json", "maps.json", "wikipedia.json",
            )),
            *([(STATE / "builds.json", "/offline/builds.json")] if inventory["planet"] else []),
            (STATE / "runtime/activate.mjs", "/app/nomad-offline-activate.mjs"),
            (STATE / "runtime/http-preload.mjs", "/app/nomad-offline-preload.mjs"),
            *((STATE / "compiled" / relative, f"/app/{relative}") for relative in PATCHES),
        ]
    ]
    for service in services["services"].values():
        service["pull_policy"] = "never"
    atomic_text(BASE / "compose.yml", json.dumps(services, indent=2) + "\n", 0o600)
    run(*COMPOSE, "config", "--quiet")


def adapt(relative, source):
    for old, new in PATCHES[relative].items():
        if source.count(old) != 1:
            raise ValueError(f"pinned image contains an unexpected {relative} ({old})")
        source = source.replace(old, new)
    return source


def wait_http(port, path="/", *, headers=None):
    url = f"http://127.0.0.1:{port}{path}"
    end = time.monotonic() + 240
    while True:
        try:
            return HTTP.open(Request(url, headers=headers or {}), timeout=5)
        except (OSError, URLError) as error:
            if time.monotonic() >= end:
                raise ValueError(f"service did not become ready at {url}: {error}") from error
            time.sleep(2)


def check_models(inventory):
    with wait_http(11434, "/api/tags") as response:
        tags = json.load(response)["models"]
    if {model["name"]: model["digest"] for model in tags} != inventory["models"]:
        raise ValueError("running Ollama tags or manifest digests differ from the lock")
    with wait_http(8080, "/api/ollama/installed-models") as response:
        models = json.load(response)
    with wait_http(8080, "/api/ollama/installed-models?include_embeddings=true") as response:
        all_models = json.load(response)
    if {model["name"] for model in all_models} != inventory["models"].keys():
        raise ValueError("Command Center did not expose the complete installed model inventory")
    chat_tags = {name for name in inventory["models"] if "embed" not in name}
    if not models or models[0]["name"] != inventory["cpu_default"] or {model["name"] for model in models} != chat_tags:
        raise ValueError("Command Center chat model inventory or CPU default differs from the lock")


def check_maps(planet):
    with wait_http(8080, "/api/maps/styles", headers={"Host": "192.168.1.10:8080"}) as response:
        styles = json.load(response)
    for name in (planet["name"], planet["derived"]["filename"]):
        if f"pmtiles://http://192.168.1.10:8080/pmtiles/{name}" not in {
            source.get("url") for source in styles["sources"].values()
        }:
            raise ValueError(f"map styles do not advertise {name} at the caller’s LAN address")
        with wait_http(8080, f"/pmtiles/{name}", headers={"Range": "bytes=0-126"}) as response:
            if response.status != 206 or len(response.read(127)) != 127:
                raise ValueError(f"Command Center did not serve a PMTiles range for {name}")


def check_services(inventory):
    endpoints = [(8080, "/api/health"), (8100, "/"), (8200, "/")]
    if inventory["models"]:
        check_models(inventory)
        endpoints.append((6333, "/readyz"))
    if inventory["planet"]:
        check_maps(inventory["planet"])
    if inventory["zim_count"]:
        endpoints.append((8090, "/catalog/v2/entries"))
    if inventory["channel"]:
        endpoints.append((8310, "/"))
    for port, path in endpoints:
        with wait_http(port, path):
            print(f"Service ready at port {port}{path}", flush=True)


def activate(inventory):
    print("Installing Docker packages offline", flush=True)
    # APT's acquire step resolves local .deb paths. Give it no repositories so
    # that step can use the staged packages without attempting network access.
    run("apt-get", "-o", "Dir::Etc::sourcelist=/dev/null", "-o", "Dir::Etc::sourceparts=-",
        "-o", "APT::Install-Recommends=false", "-o", "DPkg::Lock::Timeout=120", "-y", "install",
        *sorted((STATE / "debs").glob("*.deb")))
    run("systemctl", "enable", "--now", "docker.service")
    loaded = STATE / "images-loaded"
    if not loaded.exists():
        run("docker", "load", "--input", ARCHIVE)
    for image, expected in inventory["images"].items():
        metadata = json.loads(run("docker", "image", "inspect", "--format", "{{json .}}", image, capture=True))
        if (metadata["Os"], metadata["Architecture"]) != ("linux", "amd64") or not any(
            reference.endswith("@" + expected) for reference in metadata.get("RepoDigests") or []
        ):
            raise ValueError(f"loaded image digest or platform differs for {image}")
    if not loaded.exists():
        atomic_text(loaded, "loaded\n")

    for relative in PATCHES:
        source = run("docker", "run", "--rm", "--pull", "never", "--network", "none",
                     "--entrypoint", "cat", ADMIN, f"/app/{relative}", capture=True)
        atomic_text(STATE / "compiled" / relative, adapt(relative, source))

    if inventory["planet"]:
        prepare_maps(inventory["planet"])
    prepare_compose(inventory)
    run(*COMPOSE, "up", "-d", "--pull", "never", "--wait", "--wait-timeout", "900")
    if inventory["channel"]:
        prepare_kolibri(inventory)
    run(*COMPOSE, "exec", "-T", "admin", "node", "nomad-offline-activate.mjs")
    check_services(inventory)
    ARCHIVE.unlink(missing_ok=True)
    (STATE / "base-assets.tar.gz").unlink(missing_ok=True)
    for item in inventory["drug_parts"]:
        destination(item).unlink(missing_ok=True)
    shutil.rmtree(KOLIBRI_EXPORT, ignore_errors=True)
    atomic_text(STATE / "status", "complete\n")
    atomic_text(STATE / "complete", "complete\n")
    print("NOMAD offline provisioning complete", flush=True)


def prepare_maps(planet):
    maps = BASE / "storage/maps"
    if not (STATE / "map-assets-installed").exists():
        with tarfile.open(STATE / "base-assets.tar.gz") as source:
            for member in source:
                parts = Path(member.name).parts
                if not parts or parts[0] != "tozip" or ".." in parts or not (member.isdir() or member.isfile()):
                    raise ValueError(f"unexpected map asset path {member.name}")
                if len(parts) > 1:
                    member.name = str(Path(*parts[1:]))
                    source.extract(member, maps, filter="data")
        atomic_text(STATE / "map-assets-installed", "installed\n")

    world = maps / "pmtiles" / planet["derived"]["filename"]
    if not world.exists():
        temporary = world.with_suffix(".partial")
        temporary.unlink(missing_ok=True)
        run("docker", "run", "--rm", "--pull", "never", "--network", "none",
            "-v", f"{maps}:/maps", "--entrypoint", "pmtiles", ADMIN, "extract",
            f"/maps/pmtiles/{planet['name']}", f"/maps/pmtiles/{temporary.name}",
            f"--maxzoom={planet['derived']['maxzoom']}")
        check_world(temporary, planet)
        temporary.replace(world)
    check_world(world, planet)


def prepare_kolibri(inventory):
    if (STATE / "kolibri-imported").exists():
        return
    channel = inventory["channel"]["channel_id"]
    home = BASE / "storage/kolibri-gen2"
    image = next(name for name in inventory["images"] if name.startswith("learningequality/kolibri:"))
    command = ["docker", "run", "--rm", "--pull", "never", "--network", "none",
               "-v", f"{home}:/kolibri", "-v", f"{KOLIBRI_EXPORT}:/KOLIBRI_DATA:ro",
               image, "kolibri", "manage"]
    password = STATE / "kolibri-admin-password"
    if not password.exists():
        atomic_text(password, secrets.token_urlsafe(24) + "\n", 0o600)
    if not (STATE / "kolibri-facility").exists():
        # Kolibri logs its command line. Pass the password directly to Django
        # from stdin so it is absent from the journal and Docker configuration.
        setup = """
import sys
from django.core.management import call_command
from kolibri.core.auth.models import Facility, FacilityUser
from kolibri.core.device.utils import device_provisioned

password = sys.stdin.readline().strip()
if not device_provisioned():
    call_command('provisiondevice', interactive=False, facility='NOMAD Learning',
                 preset='informal', language_id='en', superusername='admin',
                 superuserpassword=password)
facility = Facility.objects.get(name='NOMAD Learning')
account = FacilityUser.objects.get(username='admin', dataset=facility.dataset)
assert account.is_superuser and account.check_password(password), 'Kolibri admin credentials did not match'
"""
        provisioning = [*command[:2], "-i", *command[2:], "shell", "-c", setup]
        subprocess.run(provisioning, input=password.read_text(), text=True, check=True)
        atomic_text(STATE / "kolibri-facility", "created\n")
    run(*command, "importchannel", "disk", channel, "/KOLIBRI_DATA")
    # The verified blobs are already in Kolibri’s final store. The native scan
    # registers them without the transfer command’s duplicate-space reservation.
    run(*command, "scanforcontent", "--channel-import-mode", "none", "--channels", channel)
    run(*command, "shell", "-c",
        "from kolibri.core.content.models import ChannelMetadata, LocalFile; "
        f"channel = ChannelMetadata.objects.get(id={channel!r}); "
        f"assert channel.version == {int(inventory['channel']['version'])}; "
        "assert channel.root.available, 'channel root is unavailable'; "
        f"assert LocalFile.objects.filter(available=True).count() == {len(inventory['course_files'])}, "
        "'available files differ from the complete locked channel'")
    for name, length in inventory["course_files"].items():
        if (home / "content/storage" / name[0] / name[1] / name).stat().st_size != length:
            raise ValueError(f"Kolibri file {name} differs from the complete channel")
    atomic_text(STATE / "kolibri-imported", "imported\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "stage", "activate"))
    parser.add_argument("--lock", type=Path, default=HERE.parent / "nomad.lock.json")
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--target", type=Path)
    parser.add_argument("--world", type=Path, help="local zoom-5 PMTiles extract from the locked planet")
    parser.add_argument("--approval", type=Path, help="selection and disk confirmed in the installer console")
    args = parser.parse_args()
    try:
        if args.action == "activate":
            if os.geteuid() != 0:
                parser.error("activate runs as root on the installed target")
            with (STATE / "provision.lock").open("a") as gate:
                fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if (STATE / "complete").exists():
                    return 0
                atomic_text(STATE / "status", "running\n")
                try:
                    activate(read_json(STATE / "inventory.json"))
                except Exception as error:
                    detail = str(error)
                    if isinstance(error, subprocess.CalledProcessError):
                        detail = f"{error.cmd[0]} exited with status {error.returncode}"
                    atomic_text(STATE / "status", f"failed: {detail}\n")
                    raise
        else:
            if not args.payload or not args.manifest or (args.action == "stage" and not args.target):
                parser.error("check and stage need --payload and --manifest; stage also needs --target")
            selection = read_json(args.approval)["selection"] if args.approval else None
            result = payload(args, selection)
            if args.action == "stage":
                stage(args, *result)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError, tarfile.TarError) as error:
        print(f"nomad provision {args.action}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
