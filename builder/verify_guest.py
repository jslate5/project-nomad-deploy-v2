"""Check the installed NOMAD inventory and exercise local services in the test VM."""

import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
import xml.etree.ElementTree as ET


STATE = Path("/opt/project-nomad/offline")
KOLIBRI = STATE.parent / "storage/kolibri-gen2/content/storage"
HTTP = build_opener(ProxyHandler({}))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def get(port, path):
    with HTTP.open(f"http://127.0.0.1:{port}{path}", timeout=30) as response:
        return response.read()


def api(path):
    return json.loads(get(8080, f"/api/{path}"))


def output(*command):
    return subprocess.check_output(command, text=True).strip()


def disk_used():
    filesystems = (Path("/"), Path("/boot/efi"))
    require(filesystems[1].is_mount(), "the installed EFI partition is not mounted")
    return sum((stats.f_blocks - stats.f_bfree) * stats.f_frsize
               for stats in (os.statvfs(path) for path in filesystems))


def watch_disk():
    while True:
        status = (STATE / "status").read_text().strip()
        print(f"{time.time():.0f}\t{status}\t{disk_used()}", flush=True)
        if status == "complete" or status.startswith("failed"):
            return
        time.sleep(10)


def check_images(inventory):
    for image, digest in inventory["images"].items():
        details = json.loads(output("docker", "image", "inspect", "--format", "{{json .}}", image))
        require((details["Os"], details["Architecture"]) == ("linux", "amd64")
                and any(name.endswith("@" + digest) for name in details.get("RepoDigests") or []),
                f"installed image differs from the lock: {image}")


def check_inventory(inventory):
    check_images(inventory)
    tags = json.loads(get(11434, "/api/tags"))["models"]
    installed = {model["name"]: model["digest"] for model in tags}
    expected = inventory["models"]
    missing = sorted(expected.keys() - installed.keys())
    model_counts = {"expected": len(expected), "installed": len(installed),
                    "missing": len(missing), "missing_tags": missing}
    print(f"Ollama inventory {json.dumps(model_counts)}", flush=True)
    require(installed == expected, "Ollama tag names or manifest digests differ from the lock")
    listed = api("ollama/installed-models?include_embeddings=true")
    require({model["name"] for model in listed} == expected.keys()
            and listed[0]["name"] == inventory["cpu_default"],
            "Command Center's local model list or default differs from the lock")

    archives = ET.fromstring(get(8090, "/catalog/v2/entries?count=100"))
    entries = archives.findall("{http://www.w3.org/2005/Atom}entry")
    require(len(entries) == inventory["zim_count"], "Kiwix archive count differs from the lock")
    selection = api("zim/wikipedia")["currentSelection"]
    require(selection["optionId"] == "all-maxi" and selection["status"] == "installed"
            and selection["url"] == inventory["wikipedia"]["url"],
            "Command Center did not select the locked illustrated Wikipedia")
    categories = api("zim/curated-categories")
    tiers = {item["slug"]: item["installedTierSlug"] for item in categories}
    require(len(tiers) == 6 and all(tier == f"{slug}-comprehensive" for slug, tier in tiers.items()),
            "A required Comprehensive collection is missing")

    planet = inventory["planet"]
    require(Path(planet["path"]).stat().st_size == planet["bytes"], "the installed planet size differs from the lock")
    channel = inventory["channel"]
    files = inventory["course_files"]
    check = (
        "from kolibri.core.content.models import ChannelMetadata, LocalFile; "
        f"channel = ChannelMetadata.objects.get(id={channel['channel_id']!r}); "
        f"assert channel.version == {int(channel['version'])}; assert channel.root.available; "
        f"assert LocalFile.objects.filter(available=True).count() == {len(files)}"
    )
    output("docker", "exec", "nomad_kolibri_2", "kolibri", "manage", "shell", "-c", check)
    for name, size in files.items():
        require((KOLIBRI / name[0] / name[1] / name).stat().st_size == size,
                f"Kolibri file has changed since staging: {name}")
    return {"images": len(inventory["images"]), "models": model_counts,
            "model_digests": installed, "zim_count": len(entries), "map_edition": planet["version"],
            "wikipedia": selection["filename"], "curated_tiers": tiers,
            "channel": {**channel, "available_files": len(files)}}


def index_document():
    boundary = secrets.token_hex(16)
    form = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="offline-verification.txt"\r\n'
        "Content-Type: text/plain\r\n\r\n"
        "Project NOMAD indexed this one-line document on the isolated test network.\n"
        f"\r\n--{boundary}--\r\n"
    )
    request = Request("http://127.0.0.1:8080/api/rag/upload", data=form.encode(),
                      headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with HTTP.open(request, timeout=30) as response:
        upload = json.load(response)
    name = upload["fileName"]
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        files = api("rag/files")["files"]
        record = next((record for record in files if record["fileName"] == name), None)
        if record:
            filter_ = {"must": [{"key": "source", "match": {"value": record["source"]}}]}
            request = Request("http://127.0.0.1:6333/collections/nomad_knowledge_base/points/count",
                              data=json.dumps({"filter": filter_, "exact": True}).encode(),
                              headers={"Content-Type": "application/json"})
            with HTTP.open(request, timeout=30) as response:
                vectors = json.load(response)["result"]["count"]
            if vectors:
                return {"file": name, "model": "nomic-embed-text:v1.5", "vectors": vectors}
        time.sleep(3)
    raise ValueError("Knowledge Base did not index the verification document")


def chat_reply(model):
    body = {"model": model, "stream": True,
            "messages": [{"role": "user", "content": "Complete this equation in one line: 2 + 2 ="}]}
    request = Request("http://127.0.0.1:8080/api/ollama/chat", data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json"})
    reply = ""
    with HTTP.open(request, timeout=120) as response:
        for line in response:
            if not line.startswith(b"data: "):
                continue
            event = json.loads(line.removeprefix(b"data: "))
            require(not event.get("error"), f"Command Center chat failed: {event}")
            reply += (event.get("message") or {}).get("content") or ""
            if event.get("done") or len(reply.strip()) >= 64:
                break
    require(bool(reply.strip()), "the default chat model returned no text")
    running = json.loads(get(11434, "/api/ps"))["models"]
    require(any(item["name"] == model and item["size_vram"] == 0 for item in running),
            "Ollama did not report the default chat model running on CPU only")
    return reply.strip()


def check_compact_only(inventory):
    selection = {"groups": ["wikipedia"], "wikipedia": "all-mini"}
    approval = json.loads((STATE / "selection.json").read_text())
    require(inventory["selection"] == approval["selection"] == selection
            and inventory["manifest_sha256"] == approval["manifest_sha256"]
            and inventory["peak_target_planning_bytes"] <= approval["disk"]["size"],
            "the installed inventory does not match the approved Compact selection")
    check_images(inventory)
    disks = json.loads(output("lsblk", "-dJ", "-o", "TYPE,SERIAL"))["blockdevices"]
    require([disk["serial"] for disk in disks if disk["type"] == "disk"] == ["NOMAD-VM-TARGET"],
            "the Compact verification needs the internal VM disk by itself")
    wikipedia = api("zim/wikipedia")["currentSelection"]
    require(wikipedia["optionId"] == "all-mini" and wikipedia["status"] == "installed"
            and wikipedia["url"] == inventory["wikipedia"]["url"],
            "Command Center did not register Compact Wikipedia")
    storage = STATE.parent / "storage"
    require([path.name for path in (storage / "zim").glob("*.zim")] == [wikipedia["filename"]],
            "the archived ZIMs differ from the one approved Wikipedia edition")
    archives = ET.fromstring(get(8090, "/catalog/v2/entries"))
    require(len(archives.findall("{http://www.w3.org/2005/Atom}entry")) == inventory["zim_count"] == 1,
            "Kiwix must publish one archive")
    containers = set(output("docker", "ps", "-a", "--format", "{{.Names}}").splitlines())
    require({"nomad_kiwix_server", "nomad_cyberchef", "nomad_flatnotes"} <= containers
            and not {"nomad_kolibri", "nomad_kolibri_2", "nomad_ollama", "nomad_qdrant"} & containers,
            "dedicated containers differ from the Compact-only inventory")
    for directory in ("maps", "kolibri-gen2", "ollama", "qdrant", "drug-data"):
        require(not any(path.is_file() for path in (storage / directory).rglob("*")),
                f"unexpected omitted dataset in {directory}")
    require(not (STATE / "map-assets-installed").exists() and not (STATE / "kolibri-imported").exists()
            and api("drug-reference/status")["rowCount"] == 0,
            "an omitted dataset was activated")
    for port in (8100, 8200):
        get(port, "/")
    article_path = f"/content/{Path(wikipedia['filename']).stem}/Earth"
    require(b"Earth" in get(8090, article_path), "Kiwix could not serve the offline Earth article")
    return {"selection": selection, "wikipedia": wikipedia["filename"], "article_path": article_path,
            "disk_capacity_bytes": approval["disk"]["size"],
            "estimated_peak_bytes": inventory["peak_target_planning_bytes"],
            "omitted_datasets_and_dedicated_containers_absent": True}


def check_runtime(compact_only=False):
    require((STATE / "status").read_text().strip() == "complete", "provisioning is not complete")
    require(Path("/sys/firmware/efi").is_dir(), "the guest did not boot in UEFI mode")
    for family in ("-4", "-6"):
        require(not output("ip", family, "route", "show", "default"), "the guest has a default route")
    inventory = json.loads((STATE / "inventory.json").read_text())
    if compact_only:
        return {**check_compact_only(inventory), "lock_sha256": inventory["lock_sha256"],
                "internal_used_bytes": disk_used()}
    results = check_inventory(inventory)

    chat = chat_reply(inventory["cpu_default"])
    print("Command Center streamed a reply from the CPU-only default", flush=True)
    drug = api("drug-reference/search?" + urlencode({"q": "ibuprofen", "limit": 1}))
    require(bool(drug["results"]), "no local openFDA result")
    for port in (8100, 8200):
        get(port, "/")
    knowledge_base = index_document()
    return {**results, "lock_sha256": inventory["lock_sha256"],
            "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "internal_used_bytes": disk_used(), "cpu_chat_sample": chat,
            "knowledge_base": knowledge_base, "openfda_search": "passed",
            "cyberchef_and_flatnotes_http": "passed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch-disk", action="store_true", help="sample guest filesystem use until provisioning ends")
    parser.add_argument("--compact-only", action="store_true", help="check the Compact-only VM acceptance installation")
    args = parser.parse_args()
    if args.watch_disk:
        watch_disk()
    else:
        print(json.dumps(check_runtime(args.compact_only), indent=2))
