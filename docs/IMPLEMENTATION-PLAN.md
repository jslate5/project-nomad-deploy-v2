# Build the offline Project NOMAD installer

## Project locations

Keep the source repository and temporary Linux build workspace inside Ubuntu’s WSL filesystem. Keep persistent downloads and the final Rufus image on the Windows filesystem.

| Purpose | Path |
|---|---|
| Fresh Git repository in WSL | `/home/joe-wsl/Repositories/project-nomad-deploy-v2` |
| Temporary Linux build workspace | `/home/joe-wsl/nomad-build` |
| Persistent download cache | `C:\Users\Joe\NOMAD\cache` |
| Final image for Rufus | `C:\Users\Joe\NOMAD\output\nomad-installer.img` |

WSL accesses the Windows cache at `/mnt/c/Users/Joe/NOMAD/cache` and the output folder at `/mnt/c/Users/Joe/NOMAD/output`. Use these paths as defaults in the launcher and build commands, with an option to change the data and output locations.

## Requirements

- **Build on this PC.** Develop the Linux builder in Ubuntu under WSL 2. Install a command-line program for the current Windows user. A PowerShell launcher runs the same Linux builder for the operator, who chooses where to store the downloads and the finished image.
- **Keep the complete download.** Fetch the actual packages and content listed below while the PC is online. Resume interrupted downloads and reuse verified files on subsequent builds. Keep the cache outside the repository at the path in **Project locations**.
- **Produce one installer drive image.** Deliver a UEFI-bootable `nomad-installer.img` that Rufus on Windows can write to one reusable external USB SSD. Include everything needed to install Ubuntu Desktop 26.04.1 LTS amd64, NOMAD v1.35.2 and the selected content with WAN disconnected before power-on. Reuse that SSD to install the same complete selection onto other compatible Intel or AMD UEFI computers with sufficient internal storage.
- **Install onto the laptop.** Let the operator identify and confirm the internal disk before erasure and choose their Ubuntu login. After media removal and reboot, the desktop browser and a second device on the same private Wi-Fi must be able to open Command Center and use the installed content offline.
- **Measure before buying hardware.** Report build-space needs, the minimum external-drive size and peak internal-disk space separately. Compare the internal requirement with a nominal 1 TB drive. If it exceeds 1 TB, keep the full selection on this PC and report how much space the laptop needs.
- **Deliver before the hardware arrives.** Build the real image, install it once in an offline UEFI VM, and provide a short README with build, Rufus and laptop installation instructions.

### Required content

| Include | Exact selection |
|---|---|
| Command Center and built-in tools | Management stack, Supply Depot catalog, Information Library/Kiwix, Education Platform (Gen 2)/Kolibri, AI Assistant/Ollama and Qdrant, Data Tools/CyberChef, Notes/FlatNotes, Maps and Drug Reference. |
| Wikipedia | Complete English Wikipedia **with images**. Resolve a dated `wikipedia_en_all_maxi` ZIM. |
| Curated library | Comprehensive plus all inherited tiers in **Medicine**, **Survival & Preparedness**, **Education & Reference**, **DIY & Repair**, **Agriculture & Food**, and **Computing & Technology**. Keep multilingual works included in those tiers. |
| Maps | One worldwide Protomaps planet PMTiles build with street detail, plus the base layer, styles, fonts, sprites and other local assets required by NOMAD’s viewer. |
| Education | Import the complete Khan Academy (English - US curriculum) channel `c9d7f950ab6b5a1199e3d6c10d7f0103`, including every resource in that channel. Record its version. |
| AI models | Include NOMAD v1.35.2’s three bundled recommended tags: `llama3.1:8b-text-q4_1` (about 5.1 GB), `deepseek-r1:1.5b` (about 1.1 GB), and `llama3.2:1b-text-q2_K` (about 0.58 GB). Include `nomic-embed-text:v1.5` for Knowledge Base indexing. Budget roughly 8 GB for these four models and replace that estimate with resolved file sizes in Task 1. |
| Drug data | Include every partition in one openFDA drug-label release for local search. |

## Out of scope

The following exclusions apply to all five tasks.

- **Builder interfaces.** A Windows GUI, native Windows port of the Linux build tools, web dashboard, and packaged application-store installer. The PowerShell command is the user interface.
- **Writing physical media from the builder.** USB flashing code, Rufus automation and raw writes to attached host disks. The program produces an image file and the operator selects the external drive in Rufus.
- **Additional target platforms.** ARM, legacy BIOS, Ubuntu Server, other distributions and a compatibility matrix across laptop models. The target is an Intel or AMD UEFI laptop running the pinned Ubuntu Desktop release.
- **Alternative installation modes.** Dual boot, migration of an existing operating system, preservation of an existing partition layout, unattended disk erasure, and running the finished system permanently from the installer drive.
- **Other content editions.** Additional Wikipedia languages, arbitrary Kiwix downloads, optional marketplace apps, Creator Packs, and Kolibri channels beyond the complete US curriculum listed above. Multilingual works bundled in a required Comprehensive tier stay in the image.
- **Reduced-size builds.** Sample datasets, a pilot image, selectable content tiers, and automatic trimming to fit a 1 TB disk. The capacity report informs the hardware purchase.
- **Additional AI work.** Model tags beyond the four required above, cloud inference, GPU-specific tuning, benchmarking every model, and pre-indexing all of Wikipedia. Verify the four installed tags and exercise one CPU-capable chat model and the Knowledge Base embedding model.
- **Network infrastructure.** Building a Wi-Fi hotspot, configuring the user’s router, public internet hosting, remote administration and cloud services. The laptop joins an existing private Wi-Fi network.
- **Release and maintenance systems.** Scheduled content refreshes, differential updates, public image hosting, telemetry and a multi-version release pipeline. Resuming an interrupted fetch and rebuilding from the local cache remain required.
- **Extra testing and polish.** A broad automated test suite, multiple hypervisors, hardware certification, custom branding and desktop themes. Keep the integrity, capacity and disk-selection checks in the task prompts and perform the one offline installation in Task 5.
- **Physical acceptance before purchase.** Buying hardware, flashing a physical drive, erasing a real laptop and verifying its Wi-Fi adapter are later operator actions. The README covers those steps.

## Repository and agent handoff

Launch the Linux-installed Codex CLI from the Ubuntu WSL 2 shell in the existing checkout. Use Linux Git on the current branch. On setup, confirm the paths for `codex` and `git` resolve to Linux installations. In a fresh CLI chat, verify that agent commands run in Ubuntu from the Linux checkout, `git status --short --branch` works, and the agent can create and remove a scratch file there under its normal sandbox. Use `/skills` to find `$nomad-task`. The [repository copy](../.agents/skills/nomad-task/SKILL.md) is canonical if a personal copy also appears.

Use the Linux builder entry point for development and use a real Windows PowerShell session for Windows launcher checks. Inside WSL, use the Linux paths in **Project locations**, including the mounted Windows paths for the cache and image. Where the sandbox requires approval for network access, writes outside the checkout or privileged operations, scope access to the action or to the configured directories for the task.

Use the same checkout and persistent cache for all five tasks in order. Start with `$nomad-task next`, `$nomad-task N`, or **“Read docs/IMPLEMENTATION-PLAN.md and execute Task N.”** Implement and run one task, verify its finish condition, and commit its completed work. Record the commit ID in the handoff and record exact commands with their shell, output paths and observed checks under **Task progress** so a fresh CLI chat can resume from the repository. Include the specific blocker and resume command for incomplete work. Keep source, the dependency lock and operator instructions in Git. Keep downloaded content, generated images, VM disks and credentials outside Git.

## Task 1 — Install the builder and lock the full selection

**Agent prompt.** Create the Linux command-line builder and its thin Windows launcher. Deliver a working install command, a working `prepare` command, and the resolved list of everything the offline installer will need.

- Put build logic in Linux and provide a small PowerShell entry point that calls it through `wsl.exe`, handles paths with spaces, and returns the Linux exit status. Install the command for the current user. Give the builder four actions across this plan: `prepare`, `fetch`, `build`, and `verify`. Implement each action in its assigned task. Let the operator choose the data drive and output folder once. Keep large downloads, image files, VM disks and generated credentials outside source control. Place the final image on a Windows filesystem accessible to Rufus.
- Pin the upstream NOMAD v1.35.2 source to commit `932d2a5de9a40108de74e97d3ccfcc52345ce30e`. Verify the Desktop ISO against Canonical’s signed checksum list. Resolve the release’s Compose file, helper scripts, management containers and selected app images to exact linux/amd64 versions or digests. Include Docker Engine, Compose and their missing package dependencies for the target Desktop release. Resolve against the ISO’s installed package set, since the WSL distro may differ. [Ubuntu release](https://releases.ubuntu.com/26.04/) · [NOMAD release source](https://github.com/Crosstalk-Solutions/project-nomad/tree/932d2a5de9a40108de74e97d3ccfcc52345ce30e)
- Resolve each entry in **Required content** to actual downloadable resources, including the catalogs, indexes, styles and service definitions the apps read at runtime. Deduplicate shared resources while preserving their collection memberships.
- Resolve the four exact model tags in **Required content** to manifest digests and all referenced blobs. Record unique file sizes and hashes in the lock and reuse shared blobs. Keep the selection fixed to these tags across builds. Check their availability and RAM recommendations, then choose one of the three chat tags as the CPU-capable default. An unavailable required tag remains a visible blocker. [NOMAD bundled recommended models and embedding tag](https://github.com/Crosstalk-Solutions/project-nomad/blob/932d2a5de9a40108de74e97d3ccfcc52345ce30e/admin/constants/ollama.ts)

- Write one machine-readable lock file consumed by subsequent commands. Record logical ID, version, upstream source, byte size when available, expected digest when published, and destination or import method. Freeze dated editions and resolved URLs. For a renamed archive, confirm its identity in the provider catalog. An unavailable required item remains visible and prevents declaring the full selection ready. [Pinned collections](https://github.com/Crosstalk-Solutions/project-nomad/tree/932d2a5de9a40108de74e97d3ccfcc52345ce30e/collections) · [Kolibri channel catalog](https://studio.learningequality.org/api/public/v1/channels) · [Planet builds](https://build-metadata.protomaps.dev/builds.json) · [openFDA downloads](https://api.fda.gov/download.json)
- **Finish when** the installed command runs as the current user from Windows PowerShell and writes the lock and a capacity estimate. Check that the launcher passes a path containing spaces to the Linux builder and preserves its exit code. Record the Windows command and observed result. Show cache bytes, temporary workspace, final image and VM space by physical volume. Account for the Windows volume backing a WSL virtual disk. Mark unknown sizes explicitly. Keep the target’s nominal 1 TB separate from available build storage.

## Task 2 — Download and keep the real payload on this PC

**Agent prompt.** Implement `fetch` and run it through completion against Task 1’s lock. The handoff is the actual reusable content cache, including the entire illustrated English Wikipedia archive.

- Check free space on the chosen data volume, then fetch the ISO, signed or checksummed packages, release files, container images and every content item. Use provider-supported bulk exports for structured data, including Kolibri channel databases and their content blobs, Ollama manifests and layers, and the openFDA partitions. Preserve identifiers and directory layouts needed to import these offline. Export containers with the exact local names the deployment will use. Keep shared blobs once where the format permits.
- Download big files straight to their cache location using partial filenames, resumable transfers where supported, and bounded retries. On restart reuse completed files. Check the remote edition or validator before appending to a partial file. Validate provider checksums where available, compute local SHA-256 hashes for packaged files, then publish completed entries. Keep valid bytes across interruptions, missing sources and later image rebuilds.
- Reconcile the on-disk cache with the lock, including the complete US channel resource list, every locked Ollama tag manifest and all referenced blobs by digest, map assets and inherited collection members. Inspect the Wikipedia archive’s metadata to confirm English `all-maxi`. Resolve missing items from their official providers and record any corrected source in the lock. A download script, a sample library, or a queue with jobs still running is an incomplete handoff.
- **Finish when** every required entry has verified local bytes. Print the cache path, total unique bytes and individual totals for Wikipedia, maps, courses, curated archives, models, drug data and platform dependencies. Update the capacity estimate with actual download sizes. Retain the complete cache even if the projected laptop installation exceeds 1 TB.

## Task 3 — Make NOMAD start with all content available offline

**Agent prompt.** Using the cache, implement the provisioning command the installer will run on the target Ubuntu system. Its inputs are a mounted payload and a fresh local installation. Its output is a persistent, populated NOMAD deployment under the release’s expected paths.

- Install Docker and Compose from the local package set. Load the saved linux/amd64 images, adapt the pinned Compose and app service definitions to the loaded image names, and start services without registry pulls. Supply runtime catalog data locally. Disable automatic update/download activity that would interfere with offline startup. Generate installation-specific secrets on the target and preserve them across retries.
- Copy large assets directly from the media to their final target locations. Register every ZIM with Kiwix and NOMAD’s content inventory. Install the planet file and viewer assets. Use Kolibri’s offline import mechanism for the complete US curriculum channel and initialize its facility. Restore every locked model manifest and its shared blobs to Ollama’s persistent model store. Expose all installed tags through NOMAD offline, select a small CPU-capable chat tag as the default, and connect Qdrant to the required embedding model through NOMAD’s indexing workflow. Ingest the FDA partitions into the local database. If an app needs an initial administrator, provide a usable local setup or per-install credential. Keep credentials off the image. Bring up CyberChef and FlatNotes and mark provisioning complete only after the selected apps and data are ready.
- Use a boot service for the target-side work that requires a running Docker daemon. Arrange the handoff so the installer can be removed at the instructed time. If first boot still needs input data, stage those inputs on the internal disk during installation and count them in peak space. Reuse files in their final location and remove disposable target-side import archives after successful import. An interrupted run should continue from verified files and completed imports.
- Enable normal service startup after reboot. Provide a desktop shortcut to `http://localhost:8080/` and show how to find the laptop’s Wi-Fi IPv4 address for a second device. Dashboard links opened from that device must use a reachable laptop address. Leave ordinary Ubuntu Desktop login and graphical Wi-Fi setup available.
- **Finish when** the provisioner consumes the actual cache, its local image and file references resolve, and it exposes a clear completion or failure status. Supply the exact invocation, media paths, first-boot handoff and peak target-space calculation to Task 4. Exercise the full target installation once in Task 5.

## Task 4 — Build one bootable image that Rufus can write

**Agent prompt.** Implement and run `build`. Assemble the verified cache and provisioner into one UEFI-bootable raw GPT disk image. Work on an image file on this PC. No external drive is needed.

- Create a small FAT EFI System Partition for the x86-64 bootloader and a large-file-capable data partition, such as ext4. Put the Ubuntu Desktop installer and full NOMAD payload on that same image. Keep the large ZIMs and planet file intact on the data partition. A practical boot route is GRUB on the EFI partition loading the stock live kernel and initrd from the Desktop ISO via loopback. Pass the ISO path to Ubuntu’s live boot and locate partitions by label or UUID. Verify the actual ISO paths and kernel arguments for this release. If using an unsigned EFI loader, state that this first version requires Secure Boot off.
- Configure the Desktop installer to use on-media packages and the local provisioning hook. Keep disk selection and Ubuntu identity interactive. Show the internal target’s model and capacity and require confirmation before erasure. Exclude the boot medium from install targets. Check target capacity before destructive partitioning, including peak import space, Ubuntu, containers, expanded databases and usable free space. If it is too small, display the required capacity and stop. Keep the SSD’s payload reusable across installations and generate each target’s identity and credentials independently.
- Install Ubuntu’s own EFI boot files on the internal drive. Connect the Task 3 hook to the installed system, locate the payload from the live installer, and copy all inputs needed after media removal. Surface copy or setup failures. Write the final image straight to a Windows-accessible output directory where possible. Publish it as complete only when assembly succeeds.
- **Finish when** `build` produces `nomad-installer.img`, its SHA-256 and its exact length. Inspect the partition table, EFI boot path, full payload manifest (including every model tag and its referenced blobs) and largest content file in the assembled image. Print the minimum external-drive byte capacity and the separate internal-drive requirement. Flag any shortfall against 1,000,000,000,000 bytes. Preserve the full selection and cache.

## Task 5 — Install the final image once offline and hand it over

**Agent prompt.** Implement `verify` around one end-to-end UEFI VM installation using the exact image produced in Task 4. Use this run to catch and fix packaging or startup failures, then write the short operator instructions for the future laptop.

- Boot the raw image as removable media using QEMU/OVMF or an equivalent UEFI VM. Attach one new, disposable system disk and connect the VM only to an isolated private network with no WAN route, starting before power-on. Use a decimal 1 TB virtual target if the capacity calculation permits. Otherwise use a sufficiently large sparse disk and report the measured requirement for the purchase. Confirm the host can back the actual written bytes. Supply the disk confirmation and a disposable Ubuntu login through the normal installer flow.
- At the instructed point, detach the installer and boot from the virtual internal disk. Wait for provisioning to finish, reboot once, and keep WAN disconnected. From the desktop open Command Center and the “Earth” article in full English Wikipedia, including its lead image. From a second browser on the isolated network open the dashboard by guest IP and follow a content link. This exercises the path a private Wi-Fi client will use.
- Keep verification small. Reconcile the installed inventory with the locked selection, including the complete US curriculum channel. Compare Ollama’s installed tags and manifest digests with the four required tags in the lock and confirm NOMAD lists the installed models offline. Report expected, installed and missing tag counts. Open one course lesson and a city-scale map, get one local chat reply from the CPU-capable default, index a tiny document with the embedding model, and return one local FDA search result. Check that Data Tools and Notes are openable. Fix failures through the responsible build step and rerun only what the fix affects. Record the tested image hash, peak and final disk use, and observed results in the handoff.
- Write one short README with the exact Windows commands to install the builder, choose storage, resume downloads, build and verify. Include the output path, image hash and measured drive sizes. For physical use, open Rufus, select the image, identify the external drive by model and capacity, and write it in raw/DD mode if Rufus offers a choice. For an external SSD, Rufus may require **Show advanced drive properties → List USB Hard Drives**. Explain the separate internal-disk confirmation on the laptop, the tested UEFI/Secure Boot setting, when to remove the installer, how to recognize readiness, and how to open NOMAD from another device on private Wi-Fi. [Rufus drive selection](https://github.com/pbatard/rufus/wiki/FAQ#why-doesnt-rufus-list-external-hdds-by-default) Explain how to reuse the SSD on another compatible computer, including the required CPU architecture, UEFI boot, storage, and confirmed internal-disk erasure.
- **Finish when** the complete image has installed and served content in the offline VM and the README gives the operator everything needed for Rufus. Identify physical boot and the laptop’s actual Wi-Fi adapter as unverified until the hardware arrives. The VM result and finished image are the deliverables available now.

## Task progress

| Task | Status | Output or next action |
|---|---|---|
| 1 | Complete, 2026-12-05 | Installed current-user command. Wrote `nomad.lock.json` and `C:\Users\Joe\NOMAD\output\capacity.json`. |
| 2 | Complete, 2026-12-05 | Verified 77,446 unique files totaling 440,349,624,105 bytes. The cache and reports are ready for Task 3. |
| 3 | Complete, 2026-12-05 | Verified offline activation, the full FDA import and the six Comprehensive tiers. Stage the payload and provisioner in Task 4. |
| 4 | Complete, 2026-12-05 | Published the initial image and verified its offline OVMF boot. Use the corrected Task 5 image and checksum. |
| 5 | Complete, 2026-12-06 | Verified the media-free UEFI installation and published the corrected Windows image, verification report and operator README. Physical laptop boot and Wi-Fi remain for hardware acceptance. |

### Task 1 handoff

Windows PowerShell 5.1.26100.9818 ran the following commands with process execution policy `Bypass`. The installer adds `C:\Users\Joe\AppData\Local\NOMAD\bin` to the current user's PATH and saves the chosen Windows cache and output directories in `config.json` beside `nomad.ps1`. Pass `-Cache` and `-Output` to the install script to choose different locations, including Windows paths with spaces.

```powershell
$repo = '\\wsl.localhost\Ubuntu\home\joe-wsl\Repositories\project-nomad-deploy-v2'
& (Join-Path $repo 'Install-Nomad.ps1')
$iso = 'C:\Users\Joe\Downloads\ubuntu-26.04.1-desktop-amd64.iso'
nomad.ps1 prepare -Cache 'C:\Users\Joe\NOMAD\cache with spaces' -Iso $iso
nomad.ps1 prepare -Iso $iso
nomad.ps1 fetch
```

- The space-path run printed `/mnt/c/Users/Joe/NOMAD/cache with spaces` in WSL. It returned exit 1 during dependency resolution. After the resolver fixes, the default-path run wrote the ready lock and capacity report and returned exit 0. The reserved `fetch` action returned Linux exit 2 through the launcher.
- The Linux entry point is `./nomad prepare --iso /mnt/c/Users/Joe/Downloads/ubuntu-26.04.1-desktop-amd64.iso`. A fresh resolution requires Python 3.11+, curl, GnuPG, xorriso, APT and the Ubuntu archive keyring in WSL. A rerun with the completed lock refreshes the capacity report using that frozen selection.
- Verified the existing Ubuntu ISO against Canonical's signed checksum list. APT selected four Docker packages against the ISO's `/casper/minimal.standard.en.manifest.full`. The matching ISO in Windows Downloads and matching Docker packages under `D:\nomad-payload` can seed Task 2 after it verifies their hashes. The two NOMAD sidecar tags are independently versioned and are pinned by their amd64 manifest digests.
- The lock contains 61 unique ZIMs including complete illustrated English Wikipedia dated 2026-02, the 2026-12-05 Protomaps planet archive with zoom levels through 15, Khan Academy channel version 5 with 77,315 unique files, all 14 partitions of the 2026-12-04 openFDA drug-label export, and 12 amd64 images. The four Ollama tags and 16 unique blobs total 7,102,777,828 bytes including manifests. The CPU default is `llama3.2:1b-text-q2_K`, chosen for its smaller memory footprint. The map base layer `world.pmtiles` is derived at zoom 5 from the locked planet archive.
- Preserve the cached Kolibri database, the Protomaps and openFDA catalog snapshots, and the signed Ubuntu checksum list at their locked paths under `/mnt/c/Users/Joe/NOMAD/cache`. In Python, `builder/upstream.py`'s `iter_artifacts(lock)` expands the compact Kolibri inventory into individual file records. The openFDA partition URLs are mutable and the lock records their ETags and modification dates for edition checks.

| Allocation | Physical volume | Planning bytes |
|---|---|---:|
| Download cache | C: | 450,462,667,162 |
| Temporary build workspace | C: through the Ubuntu WSL virtual disk | 8,589,934,592 |
| Final image and estimated external-drive capacity | C: | 460,545,662,330 |
| VM disk | C: through the Ubuntu WSL virtual disk | 527,524,223,959 |
| Concurrent host allocation | C: | 1,447,122,488,043 |
| Peak installed target, compared separately with a nominal 1 TB disk | Laptop internal drive | 518,934,289,367 |

C: had 3,374,691,143,680 bytes free and the WSL filesystem had 1,012,648,304,640 bytes free when the report was written. The cache includes 435,298,375,465 bytes with known sizes. The report lists image export sizes as unknown and uses planning allowances for exports, installed files, indexing, staging and filesystem overhead. The peak target estimate fits a nominal 1 TB drive. The following tasks will measure the actual requirements.


### Task 2 handoff

Run from the repository in Ubuntu WSL. The package requirements are `python3-requests`, `xorriso`, `b3sum`, and `zim-tools`. The optional `aria2` package speeds up the planet and illustrated Wikipedia transfers. Keep it available when resuming a download with an existing `.aria2` sidecar. The current WSL workspace contains unpacked Ubuntu packages for the verification tools and aria2. Run the following command to use those copies and the default Windows cache and output paths.

```bash
cd /home/joe-wsl/Repositories/project-nomad-deploy-v2
toolroot=/home/joe-wsl/nomad-build/fetch-tools
PATH="$toolroot/usr/bin:$PATH" \
LD_LIBRARY_PATH="$toolroot/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
./nomad fetch --iso /mnt/c/Users/Joe/Downloads/ubuntu-26.04.1-desktop-amd64.iso
```

- The ISO was copied from Windows Downloads and verified against the SHA-256 recorded from Canonical's signed checksum list. The resume check reused its 6,482,409,472 verified bytes. The downloader can also seed matching Docker packages from `D:\nomad-payload`.
- The Ubuntu WSL run under `nomad-task2-fetch.service` finished at 15:15 CST on 2026-12-05 with zero failures. The log is `/home/joe-wsl/nomad-build/fetch.log`. Preserve `/mnt/c/Users/Joe/NOMAD/cache` and the verification journal `/home/joe-wsl/nomad-build/fetch.sqlite3`.
- `C:\Users\Joe\NOMAD\output\cache-manifest.json` reports `complete: true`. Its lock fingerprint, full set of destinations, locked sizes, published SHA-256 digests and all 12 image references matched the lock. The fetch confirmed the English Wikipedia `maxi` metadata and reconciled all 77,315 Kolibri resources, all four Ollama tags and their blobs, and all 14 openFDA partitions.
- The 5,051,248,640-byte `images/nomad-linux-amd64.tar` retains all 12 pinned manifests and deployment names, with shared registry objects stored once. A Docker load using two pinned images under temporary tags returned the expected linux/amd64 manifest digests. Task 3 uses the complete archive for offline provisioning. The Protomaps `world.pmtiles` layer is generated from the locked planet file for the image.
- `C:\Users\Joe\NOMAD\output\capacity.json` records the measured cache size. The current image estimate is 450,230,358,412 bytes and the peak internal target estimate is 508,821,246,310 bytes, which fits a nominal 1 TB drive. Later tasks measure the actual requirements.

| Verified cache content | Unique bytes |
|---|---:|
| Wikipedia | 123,980,647,016 |
| Maps | 140,215,536,732 |
| Courses | 67,053,461,719 |
| Curated archives | 88,507,523,558 |
| Models | 7,102,777,828 |
| Drug data | 1,879,608,616 |
| Platform dependencies | 11,610,068,636 |
| Total | 440,349,624,105 |

### Task 3 handoff

The installer’s late hook runs the following command in the live Ubuntu shell as root, after Ubuntu has created the target user. Mount the image data partition at `/media/nomad` and pass the mounted Ubuntu root as `/target`. Put the complete cache under `payload/`, the lock and verified cache manifest at the partition root, the provisioner under `builder/`, and the derived zoom-5 PMTiles archive under `derived/`.

```bash
python3 /media/nomad/builder/provision.py stage \
  --lock /media/nomad/nomad.lock.json \
  --payload /media/nomad/payload \
  --manifest /media/nomad/cache-manifest.json \
  --world /media/nomad/derived/world.pmtiles \
  --target /target
```

Wait for the staging command to return exit 0 before allowing installer removal. It verifies each copied file against the cache manifest, writes the ZIMs, planet, Kolibri resources and Ollama blobs directly to their final locations, and enables `nomad-provision.service` in the target. The Docker image archive, local packages, map assets, channel database, collection catalogs and FDA partitions are also on the internal disk by then. The first boot therefore uses only the internal drive. Ubuntu can reach the desktop while provisioning runs. The desktop launcher opens `http://localhost:8080/`. For a second device on the same private Wi-Fi, read the Wi-Fi IPv4 address in Ubuntu’s connection details or with `ip -4 -br address`, then open `http://<address>:8080/`. Command Center’s links use the browser’s hostname.

On the installed Ubuntu system, use these commands to read progress, retrieve the generated Kolibri `admin` password, or retry after correcting a failure. Keep the target’s `/opt/project-nomad` directory between attempts.

```bash
sudo cat /opt/project-nomad/offline/status
sudo journalctl -b -u nomad-provision.service
sudo cat /opt/project-nomad/offline/kolibri-admin-password
sudo systemctl restart nomad-provision.service
```

The service derives the local app configuration from the locked release, runs the pinned Kolibri disk channel import and native availability scan, starts the apps with loaded local image names, and streams each FDA ZIP through NOMAD’s existing importer. It retains installation-specific secrets and records completed imports on the target. It marks the installation `complete` after the services are reachable, Command Center lists the locked default chat model, Ollama’s manifest digests match, and local drug search succeeds. Successful provisioning frees the temporary image and FDA archives.

The following Ubuntu WSL command validates the payload handoff without copying or starting services. The PMTiles 1.30.2 binary in the pinned Command Center image produced `world.pmtiles` from the locked `maps/pmtiles/20261205.pmtiles` with `pmtiles extract <planet> <world> --maxzoom=5`. The world archive is 15,059,871 bytes and its SHA-256 is `8b960261bd3e7ad0bbc0fce52ca6b9966e43d9dc24ba38090a777c3b36a46bbd`.

```bash
python3 builder/provision.py check \
  --payload /mnt/c/Users/Joe/NOMAD/cache \
  --manifest /mnt/c/Users/Joe/NOMAD/output/cache-manifest.json \
  --world /home/joe-wsl/nomad-build/task3/world.pmtiles
```

| Internal-drive allocation | Bytes |
|---|---:|
| Cache inputs staged by the installer | 433,855,628,608 |
| Derived world basemap | 15,059,871 |
| Loaded and expanded containers, planning allowance | 15,164,291,697 |
| FDA database and indexing beyond the staged ZIPs, planning allowance | 16,911,055,008 |
| Ubuntu, filesystem and free-space margin, planning allowance | 42,949,672,960 |
| Peak internal-drive planning requirement | 508,895,708,144 |
| Planning headroom on a nominal 1 TB internal drive | 491,104,291,856 |

Task 4 uses the peak planning requirement for the installer’s disk-capacity check. Task 5 measures peak and final internal-disk use in the offline Ubuntu installation.

The Ubuntu WSL preflight reconciled all 77,446 cache files and 12 image manifests. A disposable target copy verified and staged all 77,315 channel resources at their final paths. The offline Docker check mounted that course store and the remaining verified archives at the normal target paths. The test used the matching Docker packages already installed in WSL and a separate daemon in a network namespace with no default route. Ubuntu package installation, first boot from the internal disk and desktop checks remain part of the Task 5 VM install.

The runtime check matched the 12 loaded image digests and the four Ollama manifest digests, and Command Center listed `llama3.2:1b-text-q2_K` first. Its `/api/ollama/installed-models?include_embeddings=true` endpoint exposes all four tags. Kiwix published all 61 archives, with the locked illustrated English Wikipedia edition selected in Command Center. Kolibri reported version 5 and all 77,315 resources available. The map style advertised both PMTiles files using the caller’s LAN address, and Command Center served HTTP ranges for both archives. The Knowledge Base route, Qdrant, CyberChef and FlatNotes responded offline.

The isolated runtime was started from Ubuntu WSL with the command below. Its log is `/home/joe-wsl/nomad-build/task3-runtime-complete.log`, and the separate channel scan log is `/home/joe-wsl/nomad-build/task3/kolibri-scan.log`.

```bash
/mnt/c/Windows/System32/wsl.exe --distribution Ubuntu --user root --exec \
  /usr/bin/unshare --mount --net --pid --fork --mount-proc \
  /bin/bash /tmp/nomad-task3-runtime.sh smoke
```

At 18:16 CST the provisioner exited 0 and recorded `complete`. All 14 FDA ZIPs were ingested, covering 265,420 labels with zero skipped records. The offline API returned an ibuprofen search result and reported Comprehensive for all six curated categories. The disposable MySQL instance used a temporary 512 MiB buffer pool after indexing slowed. The retained status, target inventory and catalog/search check are in `/home/joe-wsl/nomad-build/task3/`. The disposable storage test is separate from the full installer and internal-disk boot in Task 5.

### Task 4 handoff

The Ubuntu WSL builder requires `grub-efi-amd64-bin`, `grub-common`, `dosfstools`, `e2fsprogs`, `fdisk`, `util-linux`, `xorriso`, `cpio` and `initramfs-tools-core`. Run `./nomad build` from the repository or `nomad.ps1 build` in Windows PowerShell with the installed launcher. The builder requests WSL sudo for its image-file loop mounts and preserves the cache, output and workspace paths of the invoking user. Pass `--cache`, `--output` and `--workspace` to override the Linux locations. The Windows launcher uses the saved storage configuration or its `-Cache` and `-Output` overrides.

This run was started in an Ubuntu WSL root shell with the following command.

```bash
cd /home/joe-wsl/Repositories/project-nomad-deploy-v2
systemd-run --unit=nomad-task4-build --property=WorkingDirectory="$PWD" \
  --property=StandardOutput=append:/home/joe-wsl/nomad-build/task4-build.log \
  --property=StandardError=inherit /usr/bin/unshare --mount --propagation private \
  ./nomad build --workspace /home/joe-wsl/nomad-build
```

The raw GPT image uses 512-byte logical sectors, a 128 MiB FAT32 EFI System Partition and one ext4 payload partition. Boot with Secure Boot disabled. GRUB loads Ubuntu's stock `/casper/vmlinuz` and `/casper/initrd` from the locked Desktop ISO and supplies a small extra initramfs archive to expose the offline installer configuration. The installer console shows each eligible disk's device path, model and byte capacity. Enter the intended internal disk path and type the displayed `ERASE /dev/…` confirmation. Then choose a local Ubuntu login. The installer leaves disk erasure gated on the typed confirmation and stops if every eligible disk is below the peak planning requirement.

Subiquity installs the standard Ubuntu Desktop source on the media and calls the Task 3 provisioner in its late hook. It checks that Ubuntu's root and EFI partitions are on the confirmed internal disk. Leave the installer attached through staging and shutdown. Once the machine is off, detach the installer, then boot the internal disk. Follow `nomad-provision.service` on first boot as in the Task 3 handoff.

The Task 4 QEMU/OVMF boot smoke check used removable USB media and `-nic none`. It booted the pinned Ubuntu 26.04.1 Desktop kernel, let casper verify the ISO, and loaded the installer configuration into Subiquity. The separate boot-test media contains the same boot configuration and locked ISO. With a 68,719,476,736-byte disposable target, the installer excluded its USB disk and stopped before partitioning. With a 1,000,000,000,000-byte disposable target, it required the exact `ERASE` confirmation and cancelled when given a different answer. Both target fixtures still had zero allocated blocks. A cold boot with the final console configuration visibly listed the eligible disk’s model, serial, path and decimal 1 TB capacity. The screens are recorded in `/home/joe-wsl/nomad-build/task4-smoke/` and `/home/joe-wsl/nomad-build/task4-console-smoke/`. The full offline installation and internal-disk boot remain Task 5.

For an interrupted rebuild, check `systemctl status nomad-task4-build.service` and `/home/joe-wsl/nomad-build/task4-build.log` in Ubuntu WSL. Rerun `./nomad build --workspace /home/joe-wsl/nomad-build` from the repository when the old process has stopped. Preserve the cache and the matching `nomad-installer.img.partial` and `nomad-installer.img.partial.json` files in the configured output directory. The partial image is checked against the cache manifest on continuation.

At 21:17 CST the Ubuntu WSL build exited 0 and published `C:\Users\Joe\NOMAD\output\nomad-installer.img` and `nomad-installer.img.sha256`. The SHA-256 is `a2d2078f53959d6a8c76fb05ca4c9eccb984e202a713f21a055b07f5b28a90c0`. The `nomad-installer.image.json` receipt and updated `capacity.json` are in the same directory. The build log is `/home/joe-wsl/nomad-build/task4-build.log`.

| Task 4 result | Exact bytes |
|---|---:|
| Complete raw image and minimum external drive | 450,367,586,304 |
| Verified cache payload in the image | 440,349,624,105 |
| Largest file, `/payload/maps/pmtiles/20261205.pmtiles` | 140,205,775,731 |
| Peak internal target planning requirement | 508,895,708,144 |
| Planning headroom on a nominal 1 TB internal drive | 491,104,291,856 |

The assembled payload reconciled all 77,446 cache files, 12 pinned container images, all four Ollama tags and their blob references, and all 77,315 Kolibri resources. Ubuntu WSL `sfdisk --verify /mnt/c/Users/Joe/NOMAD/output/nomad-installer.img` reported no errors. The EFI partition contains the x86-64 loader at `/EFI/BOOT/BOOTX64.EFI`. The internal-drive result is a planning requirement. Task 5 measures peak and final use in the full offline install.

The final-image smoke check ran in Ubuntu WSL as root using `systemd-run --unit=nomad-task4-final-boot /bin/bash /home/joe-wsl/nomad-build/task4-final-boot/run.sh`. OVMF booted the published image as removable USB media with Secure Boot off, no VM NIC and a temporary write overlay. The installer excluded the USB disk and displayed the 508,895,708,144-byte minimum before rejecting the 68,719,476,736-byte disposable target. The target had zero allocated blocks after the VM stopped. The `serial.log` and `capacity-refusal.png` are in `/home/joe-wsl/nomad-build/task4-final-boot/`. Task 5 uses the published image and its hash for the full offline installation.

### Task 5 handoff

The run started in an Ubuntu WSL root shell. The first launch began hashing the published image and had created no target. It was restarted with the installer and hash check running concurrently.

```bash
cd /home/joe-wsl/Repositories/project-nomad-deploy-v2
systemd-run --unit=nomad-task5-install --property=WorkingDirectory="$PWD" \
  --property=StandardOutput=append:/home/joe-wsl/nomad-build/task5-install.log \
  --property=StandardError=inherit ./nomad verify --workspace /home/joe-wsl/nomad-build
systemctl restart nomad-task5-install.service
```

The source is `C:\Users\Joe\NOMAD\output\nomad-installer.img`, 450,367,586,304 bytes. Its Task 4 SHA-256 is `a2d2078f53959d6a8c76fb05ca4c9eccb984e202a713f21a055b07f5b28a90c0`. The verify run protects the image with a temporary QEMU write overlay. The target is the sparse file `/home/joe-wsl/nomad-build/verify/target.raw`, presented to the guest as a 1,000,000,000,000-byte virtio disk. OVMF booted the published removable USB image and the installer excluded `/dev/sda` and presented the disposable target as `/dev/vda` with serial `NOMAD-VM-TARGET`. The verifier entered the exact `ERASE /dev/vda` phrase and supplied a disposable login. The host observed target writes after confirmation.

The Ubuntu WSL QEMU packages already present were joined by `dnsmasq-base` and `tigervnc-viewer`. The test network is a dedicated namespace with a single TAP at `192.168.247.1/24` and lease `192.168.247.2`. The namespace had only connected IPv4 and IPv6 routes. It had no gateway or WAN interface. QEMU uses OVMF with Secure Boot off. The WSL root shell confirmed KVM initialization.

Monitor the run from Ubuntu WSL. Retain the workspace and the running service during hashing and staging.

```bash
sudo systemctl status nomad-task5-install.service --no-pager
tail -f /home/joe-wsl/nomad-build/task5-install.log
tail /home/joe-wsl/nomad-build/verify/host-disk-bytes.tsv
sudo -E vncviewer /home/joe-wsl/nomad-build/verify/display.sock
```

After the installer powers off and the hash check exits successfully, use the internal disk only. The second VM phase uses the same target and UEFI variables. It omits the installer image and USB disk.

```bash
./nomad verify --workspace /home/joe-wsl/nomad-build --verify-phase boot
```

Run the second browser inside the active QEMU network namespace. Obtain the PID from `/home/joe-wsl/nomad-build/verify/qemu.pid` using `sudo cat`, enter that PID's network namespace with `sudo nsenter --target <pid> --net --`, and open `http://192.168.247.2:8080/` using a Linux browser. Before first-boot provisioning ends, copy `builder/verify_guest.py` to the guest and run it as root with `--watch-disk` to sample internal filesystem usage. After provisioning and the extra media-free reboot, run it as root without arguments for the local API and inventory checks. The browser checks cover the rendered Earth article and lead image, a course lesson, a city-scale map and the content link from the second device.

The installer shut down at 00:02 CST on December 6. The independently recalculated SHA-256 matched the Task 4 receipt. The read-only staging check measured 441,453,195,264 bytes used on the root filesystem and 6,606,848 on EFI, for 441,459,802,112 bytes total. OVMF then loaded `EFI/ubuntu/shimx64.efi` from the confirmed internal disk with the installer absent. The startup and DHCP logs are under `/home/joe-wsl/nomad-build/verify/`.

APT's `--no-download` mode rejected the basename of a local Docker package after successfully resolving the dependency set. The first boot reported `apt-get` status 100. The provisioner now disables APT repositories for the package transaction and permits APT to acquire the staged local files. On the same internal-only VM, the corrected provisioner installed the four locked Docker packages and loaded all 12 container images. The VM continued from its verified staged payload. Retain the test disk, `task5-boot.log`, and `verify/boot-serial.log` during recovery.

Windows PowerShell 5.1.26100.9818 reran `Install-Nomad.ps1` with the saved cache, output and distro values. `Get-Command nomad.ps1` recognized both `install` and `boot` for `-VerifyPhase`.

Command Center's initial migrations and reconciliation took longer than the release's 90-second health-check retry window. The container later became healthy. The provisioner now gives the first startup a 10-minute health-check grace period and waits up to 15 minutes for Compose. The resumed media-free VM provisioned successfully. The VM temporarily used a 512 MiB MySQL buffer pool during import. The 14 locked FDA archives contributed 265,420 labels with zero skipped records. The pool reverted to the release setting on reboot.

Provisioning reached `complete` at 08:22 CST. The VM rebooted once more from the internal disk without the installer. Root plus EFI filesystem use peaked at a sampled 461,370,339,328 bytes during provisioning and was 454,336,831,488 bytes at completion before reboot. The installer continues to enforce the 508,895,708,144-byte planning requirement.

The Ubuntu Firefox desktop and a separate Chrome instance in the isolated WSL network opened Command Center after that reboot. Firefox displayed the illustrated English Wikipedia Earth article and its Apollo 17 lead image. Chrome followed the Information Library tile by guest IP, showed Earth and its local image, rendered Chicago at zoom 13, played the Khan Academy lesson “Intro to addition,” and opened CyberChef and FlatNotes. Browser captures are in `/home/joe-wsl/nomad-build/verify/browser-final/`. The isolated browser log is `/home/joe-wsl/nomad-build/task5-lan-final.log`.

Windows PowerShell copied the Task 4 disk image to `nomad-installer.img.repair.partial`. Ubuntu WSL used the existing build partition helper to replace `/builder/provision.py` on that copy and reconcile all 77,446 payload paths and sizes with the original verified manifest. The resulting provisioner SHA-256 is `d38a581ad835cee48e21f36ae6faa911c68f273b9d699f985a0064c0cb86b2fb`. OVMF booted the corrected image offline and read the same provisioner hash from live media. The test excluded the removable disk and rejected its undersized target, which still had zero allocated blocks. Logs and the capacity-refusal screen are in `/home/joe-wsl/nomad-build/verify/repaired-smoke/`. The full payload was staged once. The affected provisioning phase was rerun using the corrected script on that same VM.

From the installed Ubuntu guest after the reboot, the following command exercised the runtime and reconciled it with the image's staged lock. The helper was transferred over the private VM network. Its result is captured in `verify/boot-serial.log`.

```bash
wget -qO /var/tmp/nomad-verify-guest.py http://192.168.247.1:8765/verify_guest.py
sudo python3 /var/tmp/nomad-verify-guest.py
```

The guest confirmed 12 pinned image digests, 61 Kiwix archives, six Comprehensive tiers, and 77,315 available Khan Academy resources for channel version 5. Ollama had four expected tags, four installed and zero missing. All four manifest digests matched and Command Center advertised Ollama's local inventory. The default `llama3.2:1b-text-q2_K` streamed on CPU only. Its output did not follow the arithmetic prompt. Knowledge Base indexed a one-line file using `nomic-embed-text:v1.5` and Qdrant returned one stored vector. The local FDA search returned a result. After the final reboot and content checks, internal filesystem use was 454,421,266,432 bytes. The sparse VM disk occupied 478,388,846,592 on the WSL filesystem backed by C:. The VM shut down normally and its disk was retained.

Windows PowerShell computed the image digest with `Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\Users\Joe\NOMAD\output\nomad-installer.img.repair.partial'`. The foreground session timed out, so the same command finished in a detached PowerShell process at 09:10 CST. In Ubuntu WSL, the verified copy replaced `C:\Users\Joe\NOMAD\output\nomad-installer.img`. The published file is 450,367,586,304 bytes and its SHA-256 is `31c31110f6877c261997ff650ecf4c881927250f26525820541caddad54f34ed`. The updated `nomad-installer.img.sha256`, `nomad-installer.image.json`, `nomad-installer.verify.json`, and `capacity.json` are beside it. The [operator README](../README.md) covers Rufus, internal-disk confirmation and private Wi-Fi. Test the physical laptop and its actual Wi-Fi adapter when the hardware arrives.
