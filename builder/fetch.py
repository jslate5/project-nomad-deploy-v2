"""Acquire the pinned offline payload and publish its verified inventory."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from functools import partial as bind
from io import BytesIO
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tarfile
import threading
import time
from urllib.parse import urlsplit
import zipfile

import upstream

MIB = 1024**2
GIB = 1024**3
HTTP = threading.local()


def session():
    import requests

    if not hasattr(HTTP, "session"):
        HTTP.session = requests.Session()
        HTTP.session.headers["Accept-Encoding"] = "identity"
        HTTP.session.headers["User-Agent"] = "NOMAD-offline-builder/1"
    return HTTP.session


def signature(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


class Journal:
    def __init__(self, path, cache):
        self.cache = str(cache)
        self.guard = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS verified (
            cache TEXT, path TEXT, spec TEXT, size INTEGER, mtime INTEGER,
            ctime INTEGER, sha256 TEXT, PRIMARY KEY (cache, path)
        )""")

    def close(self):
        self.db.close()

    def get(self, relative, spec, path):
        with self.guard:
            row = self.db.execute(
                "SELECT size, mtime, ctime, sha256 FROM verified WHERE cache=? AND path=? AND spec=?",
                (self.cache, relative, spec),
            ).fetchone()
        if row:
            try:
                if signature(path) == tuple(row[:3]):
                    return {"bytes": row[0], "sha256": row[3]}
            except FileNotFoundError:
                pass

    def put(self, relative, spec, path, digest):
        stamps = signature(path)
        with self.guard, self.db:
            self.db.execute("INSERT OR REPLACE INTO verified VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (self.cache, relative, spec, *stamps, digest))
        return {"bytes": stamps[0], "sha256": digest}


def fingerprint(item):
    return upstream.sha(json.dumps(item, sort_keys=True, separators=(",", ":")).encode())


def check_bytes(path, item):
    size = path.stat().st_size
    if item["bytes"] is not None and size != item["bytes"]:
        raise ValueError(f"size {size:,} disagrees with locked size {item['bytes']:,}")
    algorithm, _, expected = (item["digest"] or "sha256:").partition(":")
    if algorithm == "blake3":
        actual = upstream.run(["b3sum", "--no-names", str(path)]).strip()
        if actual != expected:
            raise ValueError("locked BLAKE3 digest mismatch")
    secondary = hashlib.new(algorithm, usedforsecurity=False) if algorithm not in ("sha256", "blake3") else None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * MIB), b""):
            digest.update(block)
            if secondary:
                secondary.update(block)
    if algorithm != "blake3" and expected:
        actual = secondary.hexdigest() if secondary else digest.hexdigest()
        if actual != expected:
            raise ValueError(f"locked {algorithm} digest mismatch")
    return digest.hexdigest()


def edition(item, headers):
    # The openFDA URLs are mutable and have no published file checksum.
    if not item["digest"]:
        for key, header in (("etag", "ETag"), ("last_modified", "Last-Modified")):
            if item.get(key) and item[key] != headers.get(header):
                raise ValueError(f"{header} differs from locked {item['version']} edition")
        if not item.get("etag") and not item.get("last_modified"):
            raise ValueError("no locked checksum or remote edition validator")


def validator(response):
    etag = response.headers.get("ETag")
    if etag and not etag.startswith("W/"):
        return etag
    return response.headers.get("Last-Modified")


def discard(partial, receipt):
    partial.unlink(missing_ok=True)
    receipt.unlink(missing_ok=True)


def source_path(url):
    parsed = urlsplit(url)
    return parsed.scheme, parsed.netloc, parsed.path


def download(item, partial, receipt, key, headers=None):
    import requests

    headers = dict(headers or {})
    url = item["url"]
    start = partial.stat().st_size if partial.is_file() else 0
    if start:
        try:
            old = json.loads(receipt.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            old = {}
        if old.get("source") == url and old.get("validator") and (
                item["digest"] or old.get("spec") == key or old["validator"] == item.get("etag")):
            with session().head(url, allow_redirects=True, headers=headers, timeout=(15, 45)) as remote:
                remote.raise_for_status()
                edition(item, remote.headers)
                if (source_path(remote.url), validator(remote)) == (source_path(old["url"]), old["validator"]):
                    headers.update({"Range": f"bytes={start}-", "If-Range": old["validator"]})
        if "Range" not in headers:
            discard(partial, receipt)
            start = 0
    with session().get(url, headers=headers, stream=True, timeout=(15, 45)) as remote:
        remote.raise_for_status()
        edition(item, remote.headers)
        if remote.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("source returned an unexpected Content-Encoding")
        if remote.status_code == 206:
            span = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", remote.headers.get("Content-Range", ""))
            if not start or not span or int(span[1]) != start or int(span[2]) != int(span[3]) - 1:
                raise ValueError("source returned an unexpected partial range")
            if item["bytes"] is not None and int(span[3]) != item["bytes"]:
                raise ValueError("source range disagrees with locked size")
            if (source_path(remote.url), validator(remote)) != (source_path(old["url"]), old["validator"]):
                discard(partial, receipt)
                raise requests.ConnectionError("remote validator changed while resuming")
        elif remote.status_code == 200:
            discard(partial, receipt)
            start = 0
        else:
            raise ValueError(f"unexpected HTTP status {remote.status_code}")
        if item["bytes"] is not None and remote.headers.get("Content-Length") is not None:
            if start + int(remote.headers["Content-Length"]) != item["bytes"]:
                raise ValueError("source length disagrees with locked size")
        receipt.write_text(json.dumps({
            "source": url, "url": remote.url.split("?", 1)[0], "validator": validator(remote), "spec": key,
        }))
        with partial.open("ab" if start else "wb") as stream:
            length = start
            for block in remote.iter_content(256 * 1024):
                length += len(block)
                if item["bytes"] is not None and length > item["bytes"]:
                    raise ValueError("source exceeded locked size")
                stream.write(block)
        if item["bytes"] is not None and length < item["bytes"]:
            raise requests.ConnectionError(f"transfer ended at {length:,} bytes")


def parallel_download(item, partial, receipt, key):
    import requests

    with session().head(item["url"], allow_redirects=True, timeout=(15, 45)) as remote:
        remote.raise_for_status()
        pinned = validator(remote)
        if (not pinned or remote.headers.get("Accept-Ranges") != "bytes"
                or remote.headers.get("Content-Length") != str(item["bytes"])):
            return False
        url = remote.url
        condition = "If-Match" if pinned.startswith('"') else "If-Unmodified-Since"
    state = partial.with_name(partial.name + ".aria2")
    if partial.exists() or state.exists():
        try:
            previous = json.loads(receipt.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            previous = {}
        if (previous.get("source") != item["url"] or previous.get("validator") != pinned
                or source_path(previous.get("url", "")) != source_path(url)):
            discard(partial, receipt)
            state.unlink(missing_ok=True)
    receipt.write_text(json.dumps({
        "source": item["url"], "url": url.split("?", 1)[0], "validator": pinned, "spec": key,
    }))
    result = subprocess.run([
        "aria2c", "--no-conf", "--continue=true", "--split=16", "--max-connection-per-server=16",
        "--min-split-size=64M", "--allow-overwrite=false", "--auto-file-renaming=false",
        "--file-allocation=none", "--max-tries=4", "--retry-wait=3", "--connect-timeout=15",
        "--timeout=45", "--auto-save-interval=5", "--summary-interval=60", "--truncate-console-readout=false",
        "--show-console-readout=true", "--enable-color=false", "--check-certificate=true",
        f"--header={condition}: {pinned}", "--header=Accept-Encoding: identity",
        "--dir", str(partial.parent), "--out", partial.name, url,
    ], check=False)
    if result.returncode != 0 or state.exists():
        raise requests.ConnectionError(f"parallel transfer exited {result.returncode}")
    return True


def content_checks(path, item):
    if edition := upstream.wikipedia_edition(item):
        flavour = edition.removeprefix("all-")
        metadata = {
            key: upstream.run(["zimdump", "show", f"--url={key}", "--ns=M", str(path)]).strip()
            for key in ("Language", "Name", "Flavour", "Date")
        }
        if (metadata["Language"] not in ("eng", "en")
                or metadata["Name"] not in ("wikipedia_en_all", f"wikipedia_en_all_{flavour}")
                or metadata["Flavour"] != flavour or not metadata["Date"].startswith(item["version"])):
            raise ValueError(f"unexpected {edition} Wikipedia metadata {metadata}")
    if item.get("import_method") == "drug-label-ingest":
        with zipfile.ZipFile(path) as archive:
            if len(archive.namelist()) != 1 or archive.testzip() is not None:
                raise ValueError("openFDA partition ZIP failed integrity checks")


def obtain(item, cache, journal, *, seed=None, extract=None, headers=None):
    import requests

    relative = item["destination"]
    key = fingerprint(item)
    target = cache / relative
    known = journal.get(relative, key, target)
    if known:
        return known
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    receipt = partial.with_name(partial.name + ".json")
    if target.is_file() and item["digest"]:
        try:
            digest = check_bytes(target, item)
        except ValueError:
            pass
        else:
            content_checks(target, item)
            return journal.put(relative, key, target, digest)
    if seed and seed.is_file() and seed.stat().st_size == item["bytes"] and not partial.exists():
        shutil.copyfile(seed, partial)
    if extract:
        discard(partial, receipt)
        source = cache / extract
        upstream.run(["xorriso", "-osirrox", "on", "-indev", str(source),
                      "-extract", item["member"], str(partial)])
    parallel_state = partial.with_name(partial.name + ".aria2")
    parallel = (item["id"] == "maps:planet" or upstream.wikipedia_edition(item)) and shutil.which("aria2c")
    if parallel_state.exists() and not parallel:
        raise ValueError("aria2c is required to resume the segmented partial file")
    for attempt in range(4):
        try:
            complete = (not parallel_state.exists() and partial.is_file()
                        and partial.stat().st_size == item["bytes"])
            if not item["digest"]:
                # A finished mutable download must retain the checked response validator.
                try:
                    recorded = json.loads(receipt.read_text()) if complete else {}
                except (FileNotFoundError, json.JSONDecodeError):
                    recorded = {}
                complete = complete and recorded.get("spec") == key and bool(recorded.get("validator"))
                if not complete and partial.is_file() and partial.stat().st_size == item["bytes"]:
                    discard(partial, receipt)
            if not complete and not (parallel and parallel_download(item, partial, receipt, key)):
                if parallel_state.exists():
                    raise ValueError("source did not confirm the validator for the segmented partial")
                download(item, partial, receipt, key, headers() if headers else None)
        except requests.HTTPError as error:
            if error.response.status_code not in (408, 425, 429, 500, 502, 503, 504) or attempt == 3:
                raise ValueError(f"HTTP {error.response.status_code} from {item['url']}") from error
        except requests.RequestException as error:
            if attempt == 3:
                raise ValueError(f"transfer failed for {item['url']}: {error.__class__.__name__}") from error
        else:
            try:
                digest = check_bytes(partial, item)
            except ValueError:
                discard(partial, receipt)
                if attempt == 3 or extract:
                    raise
            else:
                content_checks(partial, item)
                partial.replace(target)
                receipt.unlink(missing_ok=True)
                return journal.put(relative, key, target, digest)
        time.sleep(2**attempt)
    raise AssertionError("download retries exhausted")


def registry_headers(registry, repo):
    token_url, service = (
        ("https://ghcr.io/token", "ghcr.io") if registry == "ghcr.io"
        else ("https://auth.docker.io/token", "registry.docker.io")
    )
    response = session().get(token_url, params={"service": service, "scope": f"repository:{repo}:pull"},
                             timeout=(15, 45))
    response.raise_for_status()
    return {"Accept": upstream.MANIFEST_ACCEPT,
            "Authorization": f"Bearer {response.json()['token']}"}


def image_sources(images):
    objects = {}
    headers_by_path = {}
    for item in images:
        registry = urlsplit(item["url"]).netloc
        repo = urlsplit(item["url"]).path.split("/manifests/")[0].removeprefix("/v2/")
        headers = bind(registry_headers, registry, repo)
        base = item["url"].split("/manifests/")[0]
        layers = [(item["digest"], item["manifest_bytes"], item["url"])]
        layers.extend((layer["digest"], layer["size"], base + "/blobs/" + layer["digest"])
                      for layer in item["layers"])
        for digest, size, url in layers:
            relative = "blobs/sha256/" + digest.removeprefix("sha256:")
            if relative not in objects:
                objects[relative] = upstream.artifact(digest, digest, url, relative, size, digest)
                headers_by_path[relative] = headers
            elif objects[relative]["bytes"] != size:
                raise ValueError(f"conflicting registry sizes for {digest}")
    return objects, headers_by_path


def tar_json(archive, name, value):
    data = json.dumps(value).encode()
    entry = tarfile.TarInfo(name)
    entry.size = len(data)
    archive.addfile(entry, BytesIO(data))


def archive_key(images):
    return fingerprint({"format": 1, "images": images})


def docker_reference(reference):
    first, separator, _ = reference.partition("/")
    if not separator:
        return "docker.io/library/" + reference
    if "." in first or ":" in first or first == "localhost":
        return reference
    return "docker.io/" + reference


def archive_images(images, args, journal):
    target = args.cache / upstream.IMAGE_ARCHIVE
    key = archive_key(images)
    known = journal.get(upstream.IMAGE_ARCHIVE, key, target)
    if known:
        return known
    # Keep the verified, shared registry objects until the archive is published.
    staging = args.cache / "images" / ".registry"
    objects, headers = image_sources(images)
    with ThreadPoolExecutor(max_workers=8) as workers:
        pending = [
            workers.submit(obtain, item, staging, journal, headers=headers[relative])
            for relative, item in objects.items()
        ]
        for future in as_completed(pending):
            future.result()
    index, docker = [], []
    for image in images:
        manifest_path = "blobs/sha256/" + image["digest"].split(":")[1]
        manifest = json.loads((staging / manifest_path).read_text())
        config, *layers = image["layers"]
        if [manifest["config"], *manifest["layers"]] != [config, *layers]:
            raise ValueError(f"registry descriptors disagree with lock for {image['reference']}")
        config_path = "blobs/sha256/" + config["digest"].split(":")[1]
        metadata = json.loads((staging / config_path).read_text())
        if (metadata["os"], metadata["architecture"]) != ("linux", "amd64"):
            raise ValueError(f"unexpected registry image platform for {image['reference']}")
        reference = docker_reference(image["reference"])
        index.append({
            "mediaType": manifest["mediaType"], "digest": image["digest"], "size": image["manifest_bytes"],
            "platform": {"os": "linux", "architecture": "amd64"},
            "annotations": {"org.opencontainers.image.ref.name": reference,
                            "io.containerd.image.name": reference},
        })
        docker.append({
            "Config": config_path, "RepoTags": [image["reference"]],
            "Layers": ["blobs/sha256/" + layer["digest"].split(":")[1] for layer in layers],
        })
    partial = target.with_suffix(".tar.partial")
    with tarfile.open(partial, "w") as archive:
        tar_json(archive, "oci-layout", {"imageLayoutVersion": "1.0.0"})
        tar_json(archive, "index.json", {"schemaVersion": 2, "manifests": index})
        tar_json(archive, "manifest.json", docker)
        for relative in sorted(objects):
            # Normalize archive metadata so reconstructions from the same bytes agree.
            path = staging / relative
            entry = tarfile.TarInfo(relative)
            entry.size = path.stat().st_size
            with path.open("rb") as stream:
                archive.addfile(entry, stream)
    with partial.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    partial.replace(target)
    verified = journal.put(upstream.IMAGE_ARCHIVE, key, target, digest)
    shutil.rmtree(staging)
    return verified


def reconcile(lock, entries, cache):
    manifests = {entry["tag"]: entry for entry in entries if "tag" in entry}
    if set(manifests) != set(lock["ollama"]["required_tags"]):
        raise ValueError("Ollama tag inventory differs from the required tag list")
    blobs = {entry["digest"]: entry["bytes"] for entry in entries if entry["id"].startswith("ollama-blob:")}
    used = set()
    for item in manifests.values():
        manifest = json.loads((cache / item["destination"]).read_text())
        descriptors = [manifest["config"], *manifest["layers"]]
        if [layer["digest"] for layer in descriptors] != item["blobs"]:
            raise ValueError(f"Ollama manifest changed for {item['tag']}")
        for layer in descriptors:
            if blobs.get(layer["digest"]) != layer["size"]:
                raise ValueError(f"missing or inconsistent Ollama blob {layer['digest']}")
            used.add(layer["digest"])
    if used != blobs.keys():
        raise ValueError("Ollama inventory includes unreferenced blobs")

    channel = next(entry for entry in entries if entry["id"] == "kolibri:channel")
    path = cache / channel["destination"]
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        identity = db.execute("SELECT id, version, name FROM content_channelmetadata").fetchone()
        expected = (channel["channel_id"], int(channel["version"]), channel["title"])
        if identity != expected:
            raise ValueError(f"unexpected Kolibri channel database {identity}")
        rows = db.execute("SELECT DISTINCT checksum, extension, file_size FROM content_file")
        files = {f"{checksum}.{extension}": size for checksum, extension, size in rows}
    if files != channel["storage"]["objects"]:
        raise ValueError("Kolibri database resource list differs from the lock")

    catalog = json.loads((cache / "openfda/download.json").read_text())["results"]["drug"]["label"]
    partitions = {entry["url"]: entry["records"] for entry in entries
                  if entry.get("import_method") == "drug-label-ingest"
                  and entry["version"] == catalog["export_date"]}
    if partitions != {entry["file"]: entry["records"] for entry in catalog["partitions"]}:
        raise ValueError("openFDA partition inventory differs from the locked release catalog")


def acquire(item, args, journal, iso):
    if item.get("extract_from"):
        if not iso.result():
            raise ValueError("the verified Ubuntu ISO is unavailable")
        return obtain(item, args.cache, journal,
                      extract="ubuntu/" + upstream.ISO)
    seed = None
    if item["id"] == "ubuntu:desktop-iso":
        if args.iso and not args.iso.is_file():
            raise ValueError(f"specified ISO does not exist: {args.iso}")
        seed = args.iso or args.cache.parent.parent / "Downloads" / upstream.ISO
    elif item.get("import_method") == "apt-local":
        seed = Path("/mnt/d/nomad-payload") / Path(item["destination"]).name
    return obtain(item, args.cache, journal, seed=seed)


def fetch(lock, args, write_json):
    if not lock or not lock["ready"]:
        raise ValueError("run prepare to resolve the full selection before fetching")
    if not set(upstream.WIKIPEDIA_EDITIONS).issubset(map(upstream.wikipedia_edition, lock["artifacts"])):
        raise ValueError("run prepare to add the missing Wikipedia editions")
    session()
    for command in ("b3sum", "xorriso", "zimdump"):
        if not shutil.which(command):
            raise ValueError(f"{command} is required for fetch")
    args.cache.mkdir(parents=True, exist_ok=True)
    result_path = args.output / "cache-manifest.json"
    entries = list(upstream.iter_artifacts(lock))
    images = [item for item in entries if item.get("import_method") == "docker-load"]
    files = [item for item in entries if item.get("import_method") != "docker-load"]
    if len(files) != len({item["destination"] for item in files}):
        raise ValueError("multiple locked files use the same cache destination")
    verified, failures = {}, {}
    with closing(Journal(args.workspace / "fetch.sqlite3", args.cache)) as journal:
        pending = []
        for item in files:
            relative = item["destination"]
            existing = journal.get(relative, fingerprint(item), args.cache / relative)
            if existing:
                verified[relative] = existing
            else:
                pending.append(item)
        # Count unverified files at full size, since a failed integrity or edition
        # check can require downloading them again. Verified bytes stay in place.
        remaining = sum(item["bytes"] or 0 for item in pending)
        if not journal.get(upstream.IMAGE_ARCHIVE, archive_key(images), args.cache / upstream.IMAGE_ARCHIVE):
            remaining += 2 * sum(item["compressed_registry_bytes"] for item in images) + MIB
        free = shutil.disk_usage(args.cache).free
        print(f"Cache volume free {free:,} bytes; up to {remaining:,} additional payload bytes", flush=True)
        if remaining > free:
            raise ValueError("cache volume has insufficient free space")
        print(f"Journal already verifies {len(verified):,} of {len(files):,} locked payload files", flush=True)
        with (ThreadPoolExecutor(max_workers=5) as large,
              ThreadPoolExecutor(max_workers=12) as platform,
              ThreadPoolExecutor(max_workers=24) as courses,
              ThreadPoolExecutor(max_workers=1) as registry):
            futures = {registry.submit(archive_images, images, args, journal): upstream.IMAGE_ARCHIVE}
            iso_item = next(item for item in files if item["id"] == "ubuntu:desktop-iso")
            iso = large.submit(acquire, iso_item, args, journal, None)
            futures[iso] = iso_item["destination"]
            for item in sorted(pending, key=lambda item: -(item["bytes"] or 0)):
                if item == iso_item:
                    continue
                pool = courses if item.get("import_method") == "kolibri-importcontent" else (
                    large if item["bytes"] >= 256 * MIB else platform
                )
                futures[pool.submit(acquire, item, args, journal, iso)] = item["destination"]
            for count, future in enumerate(as_completed(futures), start=1):
                relative = futures[future]
                try:
                    verified[relative] = future.result()
                except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
                    failures[relative] = str(error)
                    if len(failures) <= 20:
                        print(f"{relative}: {error}", flush=True)
                if relative in verified and verified[relative]["bytes"] >= GIB:
                    print(f"Verified {relative} ({verified[relative]['bytes']:,} bytes)", flush=True)
                if count % 500 == 0 or count == len(futures):
                    print(f"Verified {len(verified):,} files, {len(failures):,} failed", flush=True)
    if not failures:
        try:
            reconcile(lock, files, args.cache)
        except (OSError, ValueError, KeyError, sqlite3.DatabaseError) as error:
            failures["inventory"] = str(error)
            print(f"Cache inventory: {error}", flush=True)
    total = sum(record["bytes"] for record in verified.values())
    write_json(result_path, {
        "schema": 1, "complete": not failures, "lock_sha256": fingerprint(lock),
        "verified_unique_bytes": total, "cache": str(args.cache),
        "images": [{"reference": item["reference"], "manifest_digest": item["digest"],
                    "archive": upstream.IMAGE_ARCHIVE} for item in images],
        "files": dict(sorted(verified.items())), "failures": dict(sorted(failures.items())),
    })
    print(f"Cache manifest {result_path}\nVerified cache total {total:,} unique bytes", flush=True)
    return verified, not failures
