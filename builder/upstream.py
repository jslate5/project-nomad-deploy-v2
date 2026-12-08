"""Resolve the fixed NOMAD payload without downloading the large content files."""

import base64
import concurrent.futures
import datetime
import hashlib
import json
import re
import sqlite3
import struct
import subprocess
import tarfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

COMMIT = "932d2a5de9a40108de74e97d3ccfcc52345ce30e"
RELEASE = "v1.35.2"
ISO = "ubuntu-26.04.1-desktop-amd64.iso"
IMAGE_ARCHIVE = "images/nomad-linux-amd64.tar"
UBUNTU = "https://releases.ubuntu.com/26.04/"
UBUNTU_KEY = "843938DF228D22F7B3742BC0D94AA3F0EFE21092"
REPO = "Crosstalk-Solutions/project-nomad"
SOURCE = f"https://codeload.github.com/{REPO}/tar.gz/{COMMIT}"
RAW = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/"
MAPS_REPO = "Crosstalk-Solutions/project-nomad-maps"
PLANET_CATALOG = "https://build-metadata.protomaps.dev/builds.json"
KOLIBRI = "https://studio.learningequality.org"
CHANNEL = "c9d7f950ab6b5a1199e3d6c10d7f0103"
FDA = "https://api.fda.gov/download.json"
KIWIX = "https://library.kiwix.org/catalog/v2/entries"
WIKIPEDIA_EDITIONS = ("all-mini", "all-nopic", "all-maxi")
DEFAULT_CHAT = "llama3.2:1b-text-q2_K"
MODELS = ("llama3.1:8b-text-q4_1", "deepseek-r1:1.5b", DEFAULT_CHAT, "nomic-embed-text:v1.5")
SEED_IMAGES = ("kiwix-serve", "qdrant", "ollama", "cyberchef", "flatnotes", "kolibri")
MANIFEST_ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))


def request(url, *, method="GET", headers=None):
    req = urllib.request.Request(url, method=method, headers=headers or {})
    return urllib.request.urlopen(req, timeout=25)


def get(url, headers=None):
    with request(url, headers=headers) as response:
        return response.read()


def get_json(url, headers=None):
    return json.loads(get(url, headers))


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def probe(url):
    with request(url, method="HEAD") as response:
        size = response.headers.get("Content-Length")
        return {
            "bytes": int(size) if size is not None else None,
            "etag": response.headers.get("ETag"),
            "last_modified": response.headers.get("Last-Modified"),
        }


def run(args):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise ValueError(f"{args[0]} returned {result.returncode}: {result.stderr.strip()[-1500:]}")
    return result.stdout


def artifact(id_, version, url, destination, bytes=None, digest=None, **metadata):
    return dict(id=id_, version=version, url=url, destination=destination,
                bytes=bytes, digest=digest, **metadata)


def resolve_many(items, resolve, entries, blockers):
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [(id_, pool.submit(resolve, spec)) for id_, spec in items]
        for id_, job in jobs:
            try:
                entries.extend(job.result())
            except (OSError, ValueError, KeyError, sqlite3.Error, ET.ParseError) as error:
                blockers.append({"id": id_, "error": str(error)})


def source_metadata(work):
    data = get(SOURCE)
    archive = work / "source.tar.gz"
    archive.write_bytes(data)
    entries = [artifact("nomad-source", RELEASE, SOURCE, "nomad/source.tar.gz",
                        len(data), sha(data), commit=COMMIT)]
    files = {}
    with tarfile.open(archive) as tar:
        for member in tar:
            path = member.name.partition("/")[2]
            if not member.isfile():
                continue
            if (path.startswith("collections/") and path.endswith(".json")
                    or path.startswith("install/") and path.endswith((".sh", ".yaml"))
                    or path in ("admin/database/seeders/service_seeder.ts", "admin/constants/ollama.ts")):
                files[path] = tar.extractfile(member).read()
    for path, content in files.items():
        if path == "collections/creator-packs.json" or "/tests/" in path:
            continue
        entries.append(artifact(f"nomad:{path}", COMMIT, RAW + path, f"nomad/{path}",
                                len(content), sha(content)))
    return files, entries


def image(ref):
    name, tag = ref.rsplit(":", 1)
    first, _, rest = name.partition("/")
    if "." in first:
        registry, repo = first, rest
    else:
        registry = "registry-1.docker.io"
        repo = name if rest else f"library/{name}"
    base = f"https://{registry}/v2/{repo}/"
    token_url = ("https://ghcr.io/token" if registry == "ghcr.io"
                 else "https://auth.docker.io/token")
    token = get_json(token_url + "?" + urllib.parse.urlencode({
        "service": "ghcr.io" if registry == "ghcr.io" else "registry.docker.io",
        "scope": f"repository:{repo}:pull",
    }))["token"]
    headers = {"Accept": MANIFEST_ACCEPT, "Authorization": f"Bearer {token}"}
    manifest = get(base + "manifests/" + tag, headers)
    content = json.loads(manifest)
    if "manifests" in content:
        platform = next((m for m in content["manifests"]
                         if m.get("platform", {}).get("os") == "linux"
                         and m["platform"].get("architecture") == "amd64"), None)
        if platform is None:
            raise ValueError(f"{ref} has no linux/amd64 manifest")
        manifest = get(base + "manifests/" + platform["digest"], headers)
        if sha(manifest) != platform["digest"]:
            raise ValueError(f"{ref} platform digest mismatch")
        content = json.loads(manifest)
    config = content["config"]
    configuration = get_json(base + "blobs/" + config["digest"], headers)
    if (configuration.get("os"), configuration.get("architecture")) != ("linux", "amd64"):
        raise ValueError(f"{ref} is not linux/amd64")
    layers = [config, *content["layers"]]
    digest = sha(manifest)
    return [artifact(f"image:{ref}", digest, base + "manifests/" + digest,
                     IMAGE_ARCHIVE,
                     digest=digest, import_method="docker-load", reference=ref, platform="linux/amd64",
                     compressed_registry_bytes=len(manifest) + sum(x["size"] for x in layers),
                     manifest_bytes=len(manifest), layers=layers)]


def release_images(files):
    compose = files["install/management_compose.yaml"].decode()
    seeder = files["admin/database/seeders/service_seeder.ts"].decode()
    refs = []
    for ref in re.findall(r"^    image: (\S+)", compose, re.M):
        if ref == "ghcr.io/crosstalk-solutions/project-nomad:latest":
            ref = ref.removesuffix("latest") + RELEASE
        refs.append(ref)
    selected = [ref for ref in re.findall(r"container_image: '([^']+)'", seeder)
                if ref.rsplit("/", 1)[-1].split(":")[0] in SEED_IMAGES]
    if len(selected) != len(SEED_IMAGES):
        raise ValueError("Pinned seeder does not match the six selected app images")
    return refs + selected


def model(tagged):
    name, tag = tagged.split(":")
    base = f"https://registry.ollama.ai/v2/library/{name}/"
    url = base + "manifests/" + urllib.parse.quote(tag, safe="")
    data = get(url, {"Accept": MANIFEST_ACCEPT})
    document = json.loads(data)
    digest = sha(data)
    items = [artifact(f"ollama:{tagged}", digest, url,
                      f"ollama/manifests/registry.ollama.ai/library/{name}/{tag}",
                      len(data), digest, tag=tagged, import_method="ollama-model-store",
                      blobs=[x["digest"] for x in [document["config"], *document["layers"]]])]
    for layer in [document["config"], *document["layers"]]:
        d = layer["digest"]
        items.append(artifact(f"ollama-blob:{d}", d, base + "blobs/" + d,
                              "ollama/blobs/" + d.replace(":", "-"), layer["size"], d,
                              import_method="ollama-model-store"))
    return items


def kiwix_selection(files):
    specs = {}
    categories = json.loads(files["collections/kiwix-categories.json"])["categories"]
    for category in categories:
        tiers = {tier["slug"]: tier for tier in category["tiers"]}
        tier = tiers[category["slug"] + "-comprehensive"]
        while True:
            for resource in tier["resources"]:
                if resource.get("type") == "dataset":
                    if resource["id"] != "openfda-drug-labels":
                        raise ValueError(f"Unrecognized collection dataset {resource['id']}")
                    continue
                spec = specs.setdefault(resource["id"], {**resource, "memberships": []})
                if spec["url"] != resource["url"]:
                    raise ValueError(f"Conflicting ZIM editions for {resource['id']}")
                spec["memberships"].append(tier["slug"])
            if not tier.get("includesTier"):
                break
            tier = tiers[tier["includesTier"]]
    for spec in wikipedia_specs(json.loads(files["collections/wikipedia.json"])):
        specs[spec["id"]] = spec
    return specs


def wikipedia_specs(manifest):
    options = {entry["id"]: entry for entry in manifest["options"]}
    for edition in WIKIPEDIA_EDITIONS:
        yield {**options[edition], "id": "wikipedia_en_" + edition.replace("-", "_"),
               "memberships": ["wikipedia"]}


def wikipedia_edition(item):
    for edition in WIKIPEDIA_EDITIONS:
        if item["id"] == "zim:wikipedia_en_" + edition.replace("-", "_"):
            return edition
    return None


def extend_wikipedia(lock, cache):
    """Add only missing editions without refreshing any of the verified pins."""
    if {wikipedia_edition(item) for item in lock["artifacts"]} >= set(WIKIPEDIA_EDITIONS):
        return False
    source = next(item for item in lock["artifacts"] if item["id"] == "nomad:collections/wikipedia.json")
    path = cache / source["destination"]
    data = path.read_bytes() if path.is_file() else get(source["url"])
    if sha(data) != source["digest"]:
        raise ValueError("Wikipedia options differ from the pinned NOMAD manifest")
    existing = {entry["id"] for entry in lock["artifacts"]}
    additions = []
    for spec in wikipedia_specs(json.loads(data)):
        if "zim:" + spec["id"] not in existing:
            additions.extend(zim(spec))
    lock["artifacts"] = sorted([*lock["artifacts"], *additions], key=lambda item: item["id"])
    return True


def zim(spec):
    url = spec["url"]
    identity = spec["id"]
    version = spec["version"]
    catalog_bytes = None
    try:
        metadata = probe(url)
    except urllib.error.HTTPError as original:
        if original.code not in (403, 404, 410):
            raise
        # OPDS separates the book name from its flavour. Verify the complete
        # filename against the pinned ID or an explicit alias.
        names = [identity, *spec.get("previous_ids", [])]
        candidates = []
        for name in names:
            book = re.sub(r"_(maxi|mini|nopic)$", "", name)
            query = urllib.parse.urlencode({"name": book, "count": 100})
            feed = ET.fromstring(get(f"{KIWIX}?{query}"))
            pattern = re.compile(re.escape(name) + r"_(\d{4}-\d{2})\.zim$")
            for link in feed.findall(".//{http://www.w3.org/2005/Atom}link"):
                href = link.attrib.get("href", "").removesuffix(".meta4")
                parsed = urllib.parse.urlsplit(href)
                match = pattern.fullmatch(Path(parsed.path).name)
                if (match and parsed.scheme == "https"
                        and parsed.hostname in ("download.kiwix.org", "lb.download.kiwix.org")
                        and link.attrib.get("type") == "application/x-zim"):
                    candidates.append((match[1], href, int(link.attrib["length"])))
        if not candidates:
            raise ValueError(f"{url} returned HTTP {original.code}; no matching OPDS edition")
        version, url, catalog_bytes = max(candidates)
        metadata = probe(url)
        if metadata["bytes"] is None:
            metadata["bytes"] = catalog_bytes

    digest = None
    try:
        ns = {"m": "urn:ietf:params:xml:ns:metalink"}
        metalink = ET.fromstring(get(url + ".meta4"))
        file = metalink.find("m:file", ns)
        if file is not None and file.attrib.get("name") == url.rsplit("/", 1)[1]:
            metalink_bytes = file.findtext("m:size", namespaces=ns)
            if metalink_bytes:
                size = int(metalink_bytes)
                if metadata["bytes"] not in (None, size, catalog_bytes):
                    raise ValueError(f"{url} disagrees with the metalink file size")
                metadata["bytes"] = size
            for algorithm in ("sha-256", "sha-1", "md5"):
                value = file.findtext(f"m:hash[@type='{algorithm}']", namespaces=ns)
                if value:
                    digest = f"{algorithm.replace('-', '')}:{value.strip()}"
                    break
    except (OSError, ET.ParseError):
        # A download URL can remain available when its optional metalink is not.
        pass
    if ("wikipedia" in spec["memberships"] and
            (not metadata["bytes"] or not digest
             or Path(urllib.parse.urlsplit(url).path).name != f"{identity}_{version}.zim")):
        raise ValueError(f"missing or inconsistent Wikipedia edition, size or checksum for {url}")
    return [artifact(f"zim:{identity}", version, url, "zim/" + url.rsplit("/", 1)[1],
                     digest=digest, memberships=spec["memberships"],
                     import_method="kiwix-library", **metadata)]


def drug_labels(work):
    catalog = get(FDA)
    export = json.loads(catalog)["results"]["drug"]["label"]
    version = export["export_date"]
    partitions = export["partitions"]
    if not partitions or sum(item["records"] for item in partitions) != export["total_records"]:
        raise ValueError("openFDA partition records disagree with the release total")
    entries = [artifact("openfda:catalog", version, FDA, "openfda/download.json",
                        len(catalog), sha(catalog), records=export["total_records"])]
    for item in partitions:
        url = item["file"]
        filename = url.rsplit("/", 1)[1]
        metadata = probe(url)
        entries.append(artifact(f"openfda:{filename}", version, url,
                                f"openfda/{version}/{filename}", records=item["records"],
                                memberships=["medicine-standard"], import_method="drug-label-ingest",
                                **metadata))
    (work / "openfda-catalog.json").write_bytes(catalog)
    entries[0]["prepare_snapshot"] = "openfda-catalog.json"
    return entries


def map_assets(_):
    commit = get_json(f"https://api.github.com/repos/{MAPS_REPO}/commits/master")["sha"]
    url = f"https://raw.githubusercontent.com/{MAPS_REPO}/{commit}/base-assets.tar.gz"
    data = get(url)
    return [artifact("maps:viewer-assets", commit, url, "maps/base-assets.tar.gz",
                     len(data), sha(data), import_method="extract-map-assets")]


def curl(url, *options):
    process = subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--location",
         "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "15",
         "--max-time", "120", *options, url], capture_output=True,
    )
    if process.returncode:
        raise ValueError(f"{url}: {process.stderr.decode(errors='replace').strip()}")
    return process.stdout


def planet(work):
    catalog = curl(PLANET_CATALOG)
    builds = json.loads(catalog)
    item = max((x for x in builds if re.fullmatch(r"[0-9]{8}\.pmtiles", x["key"])),
               key=lambda x: x["key"])
    key = item["key"]
    version = datetime.datetime.strptime(key[:8], "%Y%m%d").date().isoformat()
    url = f"https://build.protomaps.com/{key}"
    header_path = work / "planet.headers"
    header = curl(url, "--range", "0-126", "--max-filesize", "127",
                  "--dump-header", str(header_path))
    if len(header) != 127 or header[:8] != b"PMTiles\x03":
        raise ValueError(f"{url} did not return the PMTiles v3 header")
    ranges = re.findall(r"^Content-Range: bytes 0-126/(\d+)\s*$",
                        header_path.read_text(), flags=re.M | re.I)
    if not ranges or int(ranges[-1]) != item["size"]:
        raise ValueError(f"{url} download size disagrees with the provider catalog")
    min_lon, min_lat, max_lon, max_lat = struct.unpack_from("<iiii", header, 102)
    if header[101] < 14 or min_lon > -1790000000 or max_lon < 1790000000:
        raise ValueError(f"{url} does not cover the planet at street zoom")
    digest = None
    if item.get("b3sum"):
        digest = "blake3:" + item["b3sum"]
    elif item.get("md5sum"):
        digest = "md5:" + base64.b64decode(item["md5sum"], validate=True).hex()
    (work / "planet-catalog.json").write_bytes(catalog)
    return [artifact("maps:planet", version, url, f"maps/pmtiles/{key}", item["size"], digest,
                     import_method="pmtiles", maxzoom=header[101],
                     bounds=[x / 1e7 for x in (min_lon, min_lat, max_lon, max_lat)],
                     archive_style_version=item.get("version"),
                     derived_basemap={"filename": "world.pmtiles", "maxzoom": 5}),
            artifact("maps:catalog", version, PLANET_CATALOG, "maps/builds.json",
                     len(catalog), sha(catalog), prepare_snapshot="planet-catalog.json")]


def channel(work):
    url = f"{KOLIBRI}/content/databases/{CHANNEL}.sqlite3"
    path = work / "channel.sqlite3"
    curl(url, "--output", str(path), "--max-filesize", str(1024**3))
    with path.open("rb") as stream:
        digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
    with sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True) as db:
        id_, version, name = db.execute(
            "SELECT id, version, name FROM content_channelmetadata"
        ).fetchone()
        if (id_, name) != (CHANNEL, "Khan Academy (English - US curriculum)"):
            raise ValueError(f"Unexpected Kolibri channel {id_} ({name})")
        rows = db.execute("""
            SELECT DISTINCT file.checksum, file.extension, file.file_size
            FROM content_file file
        """).fetchall()
    objects = {}
    for checksum, extension, size in rows:
        if not re.fullmatch(r"[a-f0-9]{32}", checksum) or not re.fullmatch(r"[a-zA-Z0-9]+", extension):
            raise ValueError(f"Invalid Kolibri content identifier {checksum}.{extension}")
        key = f"{checksum}.{extension}"
        if objects.setdefault(key, size) != size:
            raise ValueError(f"Conflicting Kolibri file sizes for {key}")
    if not objects:
        raise ValueError("No Kolibri content files in the channel database")
    return [artifact(
        "kolibri:channel", str(version), url, f"kolibri/content/databases/{CHANNEL}.sqlite3",
        path.stat().st_size, digest, import_method="kolibri-importchannel",
        channel_id=CHANNEL, title=name, prepare_snapshot=path.name,
        storage={
            "url_root": KOLIBRI + "/content/storage",
            "destination_root": "kolibri/content/storage",
            "import_method": "kolibri-importcontent",
            "objects": dict(sorted(objects.items())),
        },
    )]


def iter_artifacts(lock):
    """Expand the compact Kolibri inventory into the same records as other files."""
    for entry in lock["artifacts"]:
        yield entry
        if "storage" not in entry:
            continue
        storage = entry["storage"]
        for name, size in storage["objects"].items():
            relative = f"{name[0]}/{name[1]}/{name}"
            yield artifact(f"kolibri:{name}", entry["version"], storage["url_root"] + "/" + relative,
                           storage["destination_root"] + "/" + relative, size,
                           f"md5:{name.split('.')[0]}", import_method=storage["import_method"])


def verified_iso(iso, work):
    checksum = get(UBUNTU + "SHA256SUMS")
    signature = get(UBUNTU + "SHA256SUMS.gpg")
    (work / "SHA256SUMS").write_bytes(checksum)
    (work / "SHA256SUMS.gpg").write_bytes(signature)
    key_url = "https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x" + UBUNTU_KEY
    keyring = work / "ubuntu-cdimage.gpg"
    (work / "ubuntu-cdimage.asc").write_bytes(get(key_url))
    run(["gpg", "--batch", "--dearmor", "--output", str(keyring), str(work / "ubuntu-cdimage.asc")])
    signatures = run(["gpgv", "--status-fd", "1", "--keyring", str(keyring),
                      str(work / "SHA256SUMS.gpg"), str(work / "SHA256SUMS")])
    if not any(line.startswith(f"[GNUPG:] VALIDSIG {UBUNTU_KEY} ")
               for line in signatures.splitlines()):
        raise ValueError("Ubuntu checksum list lacks a valid Canonical CD image signature")
    expected = next((line.split()[0] for line in checksum.decode().splitlines()
                     if line.split()[-1].lstrip("*") == ISO), None)
    if not expected:
        raise ValueError(f"Signed Ubuntu list is missing {ISO}")
    if not iso.is_file():
        raise ValueError(f"Provide the local Ubuntu Desktop ISO with --iso; missing {iso}")
    with iso.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{iso} SHA-256 {actual} does not match signed SHA-256 {expected}")
    manifest_name = "minimal.standard.en.manifest.full"
    manifest = work / manifest_name
    run(["xorriso", "-osirrox", "on", "-indev", str(iso),
         "-extract", f"/casper/{manifest_name}", str(manifest)])
    content = manifest.read_bytes()
    entries = [artifact("ubuntu:desktop-iso", "26.04.1", UBUNTU + ISO, f"ubuntu/{ISO}",
                        iso.stat().st_size, "sha256:" + expected, signing_key=UBUNTU_KEY,
                        import_method="installer-iso", installed_manifest=manifest_name)]
    for filename, data in [("SHA256SUMS", checksum), ("SHA256SUMS.gpg", signature)]:
        entries.append(artifact(f"ubuntu:{filename}", "26.04.1", UBUNTU + filename,
                                f"ubuntu/{filename}", len(data), sha(data), prepare_snapshot=filename))
    entries.append(artifact("ubuntu:desktop-installed-packages", "26.04.1", UBUNTU + ISO,
                            f"ubuntu/{manifest_name}", len(content), sha(content),
                            extract_from="ubuntu:desktop-iso", member=f"/casper/{manifest_name}"))
    return manifest, entries


def docker_packages(work, manifest):
    apt = work / "apt"
    for directory in ("lists/partial", "archives/partial"):
        (apt / directory).mkdir(parents=True)
    key_url = "https://download.docker.com/linux/ubuntu/gpg"
    key = apt / "docker.asc"
    key.write_bytes(get(key_url))
    fingerprints = run(["gpg", "--batch", "--homedir", str(apt), "--with-colons",
                        "--show-keys", str(key)])
    primary = [line.split(":")[9] for line in fingerprints.splitlines()
               if line.startswith("fpr:")]
    if not primary or primary[0] != "9DC858229FC7DD38854AE2D88D81803C0EBFCD88":
        raise ValueError("Unexpected Docker apt signing key")
    archive_key = "/usr/share/keyrings/ubuntu-archive-keyring.gpg"
    sources = apt / "sources.list"
    sources.write_text(
        f"deb [arch=amd64 signed-by={archive_key}] https://archive.ubuntu.com/ubuntu resolute main universe\n"
        f"deb [arch=amd64 signed-by={archive_key}] https://archive.ubuntu.com/ubuntu resolute-updates main universe\n"
        f"deb [arch=amd64 signed-by={archive_key}] https://security.ubuntu.com/ubuntu resolute-security main universe\n"
        f"deb [arch=amd64 signed-by={key}] https://download.docker.com/linux/ubuntu resolute stable\n")
    status = apt / "status"
    packages = []
    for row in manifest.read_text().splitlines():
        if row.startswith("snap:"):
            continue
        package, version = row.split()
        name, _, arch = package.partition(":")
        packages.append(f"Package: {name}\nStatus: install ok installed\n"
                        f"Architecture: {arch or 'amd64'}\nVersion: {version}\n")
    status.write_text("\n".join(packages))
    options = [
        "APT::Architecture=amd64", "APT::Architectures::=amd64",
        "Dir::Etc::sourcelist=" + str(sources), "Dir::Etc::sourceparts=-",
        "Dir::Etc::preferences=-", "Dir::Etc::preferencesparts=-",
        "Dir::State=" + str(apt), "Dir::State::status=" + str(status),
        "Dir::Cache=" + str(apt), "Dir::Log=" + str(apt),
        "Acquire::Languages=none", "Acquire::https::Timeout=20",
        "APT::Update::Error-Mode=any",
    ]
    args = [value for option in options for value in ("-o", option)]
    run(["apt-get", *args, "update"])
    selection = run(["apt-get", *args, "--simulate", "--no-install-recommends", "install",
                     "docker-ce", "docker-ce-cli", "containerd.io", "docker-compose-plugin"])
    entries = []
    for name, version in re.findall(r"^Inst (\S+)(?: \[[^\]]+\])? \((\S+)", selection, re.M):
        info = run(["apt-cache", *args, "show", f"{name}={version}"])
        package = dict(line.split(": ", 1) for line in info.split("\n\n")[0].splitlines()
                       if ": " in line and not line.startswith(" "))
        filename = package["Filename"]
        index_info = run(["apt-cache", *args, "policy", name])
        index = re.search(r"^\s*(?:\*\*\* )?" + re.escape(version) +
                          r"\s+\d+\n\s+\d+ (https://\S+) ", index_info, re.M)
        if not index:
            raise ValueError(f"Cannot locate signed APT index for {name}={version}")
        entries.append(artifact(f"deb:{name}", version, index[1] + "/" + filename,
                                f"ubuntu/debs/{Path(filename).name}", int(package["Size"]),
                                "sha256:" + package["SHA256"], import_method="apt-local"))
    required = {"deb:docker-ce", "deb:docker-ce-cli", "deb:containerd.io", "deb:docker-compose-plugin"}
    if not required.issubset({entry["id"] for entry in entries}):
        raise ValueError("APT resolution did not return all four Docker components")
    return entries


def resolve(iso, work):
    entries, blockers = [], []
    specs = [
        ("maps:viewer-assets", (map_assets, None)),
        ("maps:planet", (planet, work)),
        ("kolibri:channel", (channel, work)),
        ("openfda:drug-labels", (drug_labels, work)),
        *[(f"ollama:{tag}", (model, tag)) for tag in MODELS],
    ]
    try:
        files, source_entries = source_metadata(work)
        entries.extend(source_entries)
        specs.extend((f"image:{ref}", (image, ref)) for ref in release_images(files))
        specs.extend((f"zim:{id_}", (zim, spec)) for id_, spec in kiwix_selection(files).items())
    except (OSError, ValueError, KeyError) as error:
        blockers.append({"id": "nomad:source", "error": str(error)})

    def ubuntu(_):
        manifest, iso_entries = verified_iso(iso, work)
        try:
            return iso_entries + docker_packages(work, manifest)
        except (OSError, ValueError, KeyError) as error:
            blockers.append({"id": "ubuntu:docker-packages", "error": str(error)})
            return iso_entries

    specs.insert(0, ("ubuntu:desktop-iso", (ubuntu, None)))
    resolve_many(specs, lambda spec: spec[0](spec[1]), entries, blockers)
    unique = {}
    for entry in entries:
        previous = unique.setdefault(entry["id"], entry)
        if any(previous[key] != entry[key] for key in ("destination", "bytes", "digest")):
            blockers.append({"id": entry["id"], "error": "Conflicting definitions in upstream metadata"})
    return {
        "schema": 1,
        "nomad": {"version": RELEASE, "commit": COMMIT},
        "ollama": {
            "required_tags": MODELS,
            "cpu_default": DEFAULT_CHAT,
            "embedding": MODELS[-1],
            "memory_guidance": "Allow at least the loaded model's weight size in RAM, plus context and OS overhead. NOMAD recommends 4 GB system RAM for the base stack and 32 GB for its general AI setup.",
            "guidance_url": f"https://github.com/{REPO}/blob/{COMMIT}/README.md#device-requirements",
        },
        "ready": not blockers,
        "artifacts": sorted(unique.values(), key=lambda item: item["id"]),
        "blockers": sorted(blockers, key=lambda item: item["id"]),
    }
