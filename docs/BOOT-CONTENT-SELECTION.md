# Boot-time NOMAD content selection

Build one reusable offline installer SSD that lets the operator choose what to install on each computer. Support any eligible internal disk that meets the peak space requirement for the operator’s selection. Use its detected capacity in bytes, with no fixed SSD sizes or size-specific presets.

## 1. Package the choices on one installer

- Reuse the verified cache and existing Illustrated Wikipedia archive. Extend the lock and download pipeline to include Compact (article introductions and infoboxes) and No Images (full article text). Verify each edition’s identity, size, and checksum. Carry all three on the external SSD.
- Generate a content catalog from the verified payload. Use one calculation for the checklist and staging. Count core Ubuntu and NOMAD, the existing Docker archive and image expansion, selected files, temporary import space, and the existing safety margin. Count shared files once and only the selected Wikipedia edition. Report the external image size separately.

## 2. Choose content before erasing the disk

- Use the existing installer console. Show eligible internal disks with their model, path, and capacity, excluding the installer drive. Let the operator choose a disk before applying the capacity check.
- Show six keyboard-operated checkboxes, initially checked: Wikipedia, Worldwide Maps, Khan Academy, Curated Library (all six subjects), Local AI (all four models), and Drug Reference. When Wikipedia is enabled, offer Compact, No Images, or Full Illustrated, with Full Illustrated selected initially. Clearing every box installs Ubuntu, Command Center, CyberChef, and Notes.
- Show the selected disk capacity, estimated peak space required, and remaining space or shortfall. Recalculate as choices change. If the selection exceeds capacity, allow edits, a different target, or cancellation. Once it fits, show the choices and disk together and require the existing exact typed erase confirmation before partitioning.

## 3. Install and verify the selected content

- Persist the approved selection with the target identity and media manifest. Stage only selected datasets and their dependencies. Make retries honor the same selection. First boot uses the resulting inventory to import content, start services, and register installed resources. Start Kiwix for either Wikipedia or Curated Library, Kolibri for Khan Academy, and Ollama and Qdrant for Local AI. Run map setup and drug indexing only when selected.
- Rebuild the image and record its checksum and exact external-drive requirement. Update the operator README with the checklist and capacity display.
- **Acceptance check:** Use one disposable offline VM whose disk fits a reduced selection and is too small for the default. At the checklist, verify that the full default matches the existing full payload and is blocked on this disk. Switch between Wikipedia editions to check the displayed sizes, then select Compact Wikipedia only and complete the install. Remove the installer, boot the internal disk, and open a Wikipedia article from Command Center. Confirm provisioning finishes and omitted datasets and dedicated services are absent. This single run covers the size check, content selection, staging, and offline use.
