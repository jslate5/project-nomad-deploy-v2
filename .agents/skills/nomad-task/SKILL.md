---
name: nomad-task
description: Implement or resume one of the five Project NOMAD offline installer tasks in project-nomad-deploy-v2. Use for the next task or an explicit task number from 1 through 5.
---

# Execute one NOMAD installer task

Invoke `$nomad-task` or `$nomad-task next` to resume the sequence. Invoke `$nomad-task 2` to select Task 2. Execute one task per invocation.

## Repository and runtime

Use the Linux-installed Codex CLI from the Ubuntu WSL 2 shell in `/home/joe-wsl/Repositories/project-nomad-deploy-v2`. This repository copy is canonical. Use `/skills` to find it in the CLI. Check `pwd` and `WSL_DISTRO_NAME` in a fresh chat. If the agent is running in Windows or sees a UNC working directory, resume from the Ubuntu shell.

Start with Linux `git status --short --branch`. Preserve user changes and stay on the current branch unless directed otherwise. Read [the implementation plan](../../../docs/IMPLEMENTATION-PLAN.md), including Project locations, Requirements, Required content, Out of scope, Repository and agent handoff, and any Task progress. The plan defines the task and its finish condition.

Use the plan's Linux paths and honor the operator's storage overrides. Keep temporary work on the WSL filesystem and preserve the mounted Windows cache and output directories across sessions. Use the Linux builder entry point for development and real Windows PowerShell for the installed launcher check. Record the shell with the actual result. Request only the permissions needed for task-specific network access, external paths or privileged commands when the sandbox requires them.

## Task selection and execution

1. For `next` or an omitted number, choose the earliest task whose **Finish when** condition remains unmet. Resume partial work using its recorded command and outputs. For an explicit number, check prerequisites and execute that task. Report a completed task from its recorded outcome unless asked to rerun it. If all five are complete, report the final image and verification result.
2. Implement and run the selected task through its normal entry point. Task 1 installs and checks the PowerShell launcher, runs `prepare`, and writes the dependency lock and capacity estimate. Task 2 implements and completes `fetch`. Task 3 provisions the offline target. Task 4 implements `build` and produces the complete bootable image. Task 5 runs `verify` in an offline UEFI VM and writes the operator README.
3. Follow the plan's full content selection. Task 2 requires verified local bytes for every locked item. Retain the cache across retries and builds. Report actual capacity needs even if they exceed 1 TB.
4. Run the checks assigned to the task. In Task 5, detach the installer before the final internal-disk boot. The image and offline VM run can complete before physical hardware is available. The operator uses Rufus to write the external SSD and verifies the laptop and its Wi-Fi adapter when hardware arrives.
5. Diagnose failures and continue authorized recovery within the selected task. For a blocker, finish independent work and record the failed action, error, retained outputs and exact resume command. Keep the task incomplete until its finish condition is observed. Ask before changing the chosen deliverable or scope.

## Record and hand off

Maintain a compact **Task progress** section at the end of the plan, with one row per task. Record the status, exact commands and their shell, output paths, observed checks and the next task or blocker. Include enough detail for a fresh CLI chat to resume from the checkout and cache.

Review the implementation and plan for consistency. Update affected instructions when implementation details change within scope and record the reason. Keep the existing finish conditions and lightweight verification scope.

Review the diff and commit the completed deliverables, progress record and related plan updates. Stage only related files. Report the task number, result, commit, checks, output paths, plan changes and next task. If blocked, report the partial state and resume action. End after this task unless the user asks for more than one.
