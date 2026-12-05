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
| 2 | Fetch running, 2026-12-05 | The WSL user service is downloading the full cache. Check the Task 2 handoff for the latest verified checkpoint and resume command. |
| 3 | Pending | Provision the offline target from the verified cache. |
| 4 | Pending | Assemble the bootable installer image. |
| 5 | Pending | Install the image in the offline UEFI VM and write the operator README. |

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
- Preserve `/mnt/c/Users/Joe/NOMAD/cache`, including partial downloads and the registry staging directory, and `/home/joe-wsl/nomad-build/fetch.sqlite3` and its SQLite sidecars. The journal records each published file's size and SHA-256 for reuse. The current fetch runs as the transient WSL user service `nomad-task2-fetch.service`. Use `systemctl --user status nomad-task2-fetch.service` to check it and `tail -f /home/joe-wsl/nomad-build/fetch.log` to follow the log. If the service exits without a complete manifest, run the command above again.
- The lock points all 12 image entries to `images/nomad-linux-amd64.tar`. The archive keeps each shared registry object once and retains the pinned manifests and deployment image names. A Docker load using two pinned images under temporary tags returned the expected linux/amd64 manifest digests. The full archive still needs to finish.
- In the live run, the 123,980,647,016-byte Wikipedia archive and 140,205,775,731-byte planet archive are still downloading. The remaining payload and final reconciliation are pending. The pinned Kolibri database matched all 77,315 locked resource records, and a separately fetched Studio resource passed its checksum and size checks.
- At 11:49 CST on 2026-12-05, Ubuntu WSL reported `nomad-task2-fetch.service` active. Both large downloads were progressing. The refreshed capacity report on C: records 17 published files totaling 7,569,467,534 verified bytes and marks the cache incomplete. The live estimates for the Wikipedia and planet transfers were about 27 and 42 hours respectively at their observed rates.
- On completion, `C:\Users\Joe\NOMAD\output\cache-manifest.json` must show `complete: true` and list the verified SHA-256 and size of each payload file. `capacity.json` then reports the measured cache totals separately from estimated image and target sizes. The Protomaps `world.pmtiles` layer is generated from the locked planet file for the image.
