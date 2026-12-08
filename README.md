# Project NOMAD offline installer

The installer puts Ubuntu Desktop 26.04.1 LTS and Project NOMAD v1.35.2 on an Intel or AMD UEFI computer. One installer SSD carries three English Wikipedia editions, the six Comprehensive collections, worldwide street maps, the complete English US Khan Academy channel, four local AI models, and the openFDA drug-label release. Choose which content to install on each computer at boot.

## Build on Windows

Run in Windows PowerShell from the account that owns the Ubuntu WSL distribution. The installer saves the Windows cache and output paths for that account. Change the two paths on the first command to use a different drive. Keep the cache between runs.

```powershell
Set-ExecutionPolicy -Scope Process Bypass
$repo = '\\wsl.localhost\Ubuntu\home\joe-wsl\Repositories\project-nomad-deploy-v2'
& (Join-Path $repo 'Install-Nomad.ps1') -Cache 'C:\Users\Joe\NOMAD\cache' -Output 'C:\Users\Joe\NOMAD\boot-content'
$iso = 'C:\Users\Joe\Downloads\ubuntu-26.04.1-desktop-amd64.iso'
nomad.ps1 prepare -Iso $iso
nomad.ps1 fetch -Iso $iso
nomad.ps1 build
```

Rerun the same `fetch` command to resume downloads. If you are updating an earlier verified installer cache, run `prepare` and `fetch` to add the two Wikipedia editions while reusing the existing payload. The [implementation plan](docs/IMPLEMENTATION-PLAN.md) lists the WSL package prerequisites and build-space breakdown.

The image is `C:\Users\Joe\NOMAD\boot-content\nomad-installer.img`. Use the path you supplied to `-Output` if you stored it elsewhere. Compare its SHA-256 with `nomad-installer.img.sha256` in the same directory.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\Users\Joe\NOMAD\boot-content\nomad-installer.img'
```

The image for the checked-in lock requires an external SSD with at least **516,894,490,624 bytes**. The published image has SHA-256 `34f60bea63d26eb412ef0cf8624472343beeb55249ca202c159f46899caa979d`. The image receipt `nomad-installer.image.json` records the exact external requirement and SHA-256 for each build. The internal disk requirement depends on the checklist. The console shows the requirement for the selected disk and content before allowing erasure.

## Verify in WSL before using the laptop

Install `qemu-system-x86`, `ovmf`, `dnsmasq-base`, and `tigervnc-viewer` in Ubuntu WSL. Set `--output` to the folder containing the image. Start a disposable VM on the isolated network with a fresh workspace. This example uses an 80,000,000,000-byte disk for the Compact-only acceptance check.

```bash
./nomad verify --workspace "$HOME/nomad-compact-vm" --output /mnt/c/Users/Joe/NOMAD/boot-content --verify-target-bytes 80000000000
```

In a second WSL terminal, open the VM console.

```bash
sudo -E vncviewer "$HOME/nomad-compact-vm/verify/display.sock"
```

Select the disposable disk. Confirm that the full default exceeds its capacity and that Enter stays on the checklist. Switch through the three Wikipedia editions and compare the displayed requirements. Select Compact, clear the other five boxes, and complete the install with a throwaway login.

After installer shutdown, boot the same VM with only its internal disk attached. Reopen the console and wait for provisioning to finish.

```bash
./nomad verify --workspace "$HOME/nomad-compact-vm" --verify-phase boot
```

Open Command Center at `http://localhost:8080/` in the guest. Open **Information Library** and read the Earth article. Copy `builder/verify_guest.py` into the guest and run `sudo python3 verify_guest.py --compact-only` there to check provisioning, the installed edition, and the omitted datasets and services.

The published image passed this check on an 80,000,000,000-byte offline VM disk. The full default required an estimated 508,884,816,125 bytes and was blocked. Compact-only required an estimated 75,751,427,592 bytes, and the VM used 35,766,771,712 bytes after provisioning. The guest and browser results are recorded in `nomad-installer.verify.json` beside the image.

## Write and use the external SSD

1. Back up the external SSD. In Rufus, select the image, then select the external SSD by model and capacity. Under **Show advanced drive properties**, enable **List USB Hard Drives** if Rufus hides it. Start the write and select raw/DD mode if prompted. This overwrites the external SSD. [Rufus drive selection](https://github.com/pbatard/rufus/wiki/FAQ#why-doesnt-rufus-list-external-hdds-by-default)
2. Back up the laptop’s internal disk and disconnect WAN before powering on. Attach the SSD, disable Secure Boot, and select the external SSD’s UEFI entry in the firmware boot menu.
3. At the NOMAD installer console, match the internal disk by its displayed model, path, and capacity. Enter its device path to open the content checklist.
   - Use **Up/Down** to move and **Space** to toggle Wikipedia, Worldwide Maps, Khan Academy, Curated Library, Local AI, and Drug Reference. All six start checked.
   - On the Wikipedia row, use **Left/Right** to choose **Compact** (article introductions and infoboxes), **No Images** (full article text), or **Full Illustrated** (the default).
   - Check the detected disk capacity, estimated peak space, and remaining space or shortfall. Clear choices to reduce space, press **D** to choose a different disk, or press **Q** to cancel. Clearing all six installs Ubuntu, Command Center, CyberChef, and Notes.
   - When the selection fits, press **Enter** to review it with the target disk. Type the displayed `ERASE /dev/…` exactly to erase that disk. Choose a local Ubuntu login when prompted and leave the installer attached until the computer powers off.
4. Remove the external SSD while the machine is off and boot the internal disk. On the Ubuntu desktop, wait for `sudo cat /opt/project-nomad/offline/status` to show `complete`. To follow provisioning, run `sudo journalctl -fu nomad-provision.service`. Open **NOMAD Command Center** from the applications menu or browse to `http://localhost:8080/`.
5. Join the same private Wi-Fi on both devices, with WAN still disconnected. Find the laptop’s Wi-Fi IPv4 address in Ubuntu’s connection details or with `ip -4 -br address`. On the second device, open `http://<laptop-ip>:8080/` and follow a content link.

Reuse the external SSD on another compatible Intel or AMD UEFI computer with sufficient internal storage. Each installation requires its own internal-disk selection and typed erasure confirmation. Physical laptop boot and the laptop’s actual Wi-Fi adapter remain to be checked when the hardware arrives.
