# Project NOMAD offline installer

The installer puts Ubuntu Desktop 26.04.1 LTS and Project NOMAD v1.35.2 on an Intel or AMD UEFI computer. It includes illustrated English Wikipedia, the six Comprehensive collections, worldwide street maps, the complete English US Khan Academy channel, four local AI models, and the openFDA drug-label release.

## Build on Windows

Run in Windows PowerShell from the account that owns the Ubuntu WSL distribution. The installer saves the Windows cache and output paths for that account. Change the two paths on the first command to use a different drive. Keep the cache between runs.

```powershell
Set-ExecutionPolicy -Scope Process Bypass
$repo = '\\wsl.localhost\Ubuntu\home\joe-wsl\Repositories\project-nomad-deploy-v2'
& (Join-Path $repo 'Install-Nomad.ps1') -Cache 'C:\Users\Joe\NOMAD\cache' -Output 'C:\Users\Joe\NOMAD\output'
$iso = 'C:\Users\Joe\Downloads\ubuntu-26.04.1-desktop-amd64.iso'
nomad.ps1 prepare -Iso $iso
nomad.ps1 fetch -Iso $iso
nomad.ps1 build
```

Rerun the same `fetch` command to resume downloads. If you have already completed the cache, start at `build` to recreate the image. The [implementation plan](docs/IMPLEMENTATION-PLAN.md) lists the WSL package prerequisites and build-space breakdown.

The image is `C:\Users\Joe\NOMAD\output\nomad-installer.img`. Use the path you supplied to `-Output` if you stored it elsewhere. Compare its SHA-256 with `nomad-installer.img.sha256` in the same directory.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\Users\Joe\NOMAD\output\nomad-installer.img'
```

| Allocation | Bytes |
|---|---:|
| Reusable download cache | 440,349,624,105 |
| Image and minimum external SSD capacity | 450,367,586,304 |
| Internal disk capacity required by the installer | 508,895,708,144 |
| Peak internal filesystem use observed in the VM | 461,370,339,328 |
| Final internal filesystem use after the VM reboot | 454,421,266,432 |

The published image SHA-256 is `31c31110f6877c261997ff650ecf4c881927250f26525820541caddad54f34ed`. A nominal 1 TB internal disk meets the installer’s capacity check. The measured offline VM results are in `nomad-installer.verify.json` beside the image.

## Verify in WSL before using the laptop

Install `qemu-system-x86`, `ovmf`, `dnsmasq-base`, and `tigervnc-viewer` in Ubuntu WSL. Use two terminal windows. From Windows PowerShell, run the installer VM and leave its command running. In Ubuntu WSL, open the VNC console and follow the installer prompts using the displayed disposable disk and a throwaway login.

```powershell
nomad.ps1 verify
```

```bash
sudo -E vncviewer "$HOME/nomad-build/verify/display.sock"
```

When the installer shuts down and the command returns, launch the same VM with only its internal disk attached. Reopen the VNC console. Wait for provisioning, then reboot the guest once. The VM has its own local network with no gateway or WAN interface. From a second WSL browser running in that network namespace, open `http://192.168.247.2:8080/`. The [Task 5 handoff](docs/IMPLEMENTATION-PLAN.md#task-5-handoff) records the verification commands and results.

```powershell
nomad.ps1 verify -VerifyPhase boot
```

## Write and use the external SSD

1. Back up the external SSD. In Rufus, select the image, then select the external SSD by model and capacity. Under **Show advanced drive properties**, enable **List USB Hard Drives** if Rufus hides it. Start the write and select raw/DD mode if prompted. This overwrites the external SSD. [Rufus drive selection](https://github.com/pbatard/rufus/wiki/FAQ#why-doesnt-rufus-list-external-hdds-by-default)
2. Back up the laptop’s internal disk and disconnect WAN before powering on. Attach the SSD, disable Secure Boot, and select the external SSD’s UEFI entry in the firmware boot menu.
3. At the NOMAD installer console, match the internal disk’s displayed model and capacity. Enter its device path and type the displayed `ERASE /dev/…` confirmation. This erases that internal disk. Choose a local Ubuntu login when prompted. Leave the external SSD attached until the machine powers off.
4. Remove the external SSD while the machine is off and boot the internal disk. On the Ubuntu desktop, wait for `sudo cat /opt/project-nomad/offline/status` to show `complete`. To follow provisioning, run `sudo journalctl -fu nomad-provision.service`. Open **NOMAD Command Center** from the applications menu or browse to `http://localhost:8080/`.
5. Join the same private Wi-Fi on both devices, with WAN still disconnected. Find the laptop’s Wi-Fi IPv4 address in Ubuntu’s connection details or with `ip -4 -br address`. On the second device, open `http://<laptop-ip>:8080/` and follow a content link.

Reuse the external SSD on another compatible Intel or AMD UEFI computer with sufficient internal storage. Each installation requires its own internal-disk selection and typed erasure confirmation. Physical laptop boot and the laptop’s actual Wi-Fi adapter remain to be checked when the hardware arrives.
