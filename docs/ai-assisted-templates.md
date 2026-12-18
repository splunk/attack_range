# AI-assisted template development

You can ask an AI coding agent to write a template for you. Describe the lab in plain language, or point it at a threat report, and the agent writes the documents, picks or writes the Ansible roles, validates the result, and tells you what it could not check. The repository ships everything the agent needs:

| Piece | Where | What it gives the agent |
|---|---|---|
| Agent instructions | [`CLAUDE.md`](../CLAUDE.md) | How a build works, the workflow for a new template, the configuration language, the bundled templates and roles, the rules that are easy to get wrong, and how to validate |
| Ansible Galaxy MCP server | [`mcp-servers/galaxy`](../mcp-servers/galaxy/README.md), registered in [`.mcp.json`](../.mcp.json) as `ansible-galaxy` | Search for roles and collections on Galaxy, read a role's variables and supported platforms, read module specs, and grade documentation. It uses the public Galaxy API and needs no credentials. |
| Skills | Pinned in [`skills-lock.json`](../skills-lock.json), installed with the `skills` CLI into `.claude/skills` | Ansible skills from the [Ansible AI forge](https://github.com/ansible-community/ai-forge): write roles and tasks to Red Hat CoP good practices (`write-content`), write Molecule tests (`write-content-tests`), write modules and their tests (`write-module`, `write-module-tests`), and review code for simplicity (`ansible-zen`). A Terraform skill (`terraform-skill`) helps with the generated Terraform. |

The instructions and the MCP server are in git. The skills aren't: you install them once from `skills-lock.json` (see [Install the skills](#install-the-skills)). The instructions are written for [Claude Code](https://claude.com/claude-code), which reads `CLAUDE.md`, `.mcp.json`, and `.claude/` on its own. Other agents can use the same files if you point them at `CLAUDE.md` and register the MCP server yourself.

## Set up

1. Install Claude Code and [uv](https://docs.astral.sh/uv/). The MCP server runs with `uv run`.
2. Start Claude Code in the root of the attack_range checkout.
3. [Install the skills](#install-the-skills).
4. Approve the `ansible-galaxy` server when Claude Code asks, the first time. To check it later, run `/mcp` in Claude Code, or `claude mcp get ansible-galaxy` in a shell.

The agent validates templates with `uv run python`, so the [development setup](getting-started.md#option-2-without-docker) must work in the checkout.

### Install the skills

The [`skills`](https://www.npmjs.com/package/skills) CLI installs the skills from `skills-lock.json`, which pins each one to a commit of its GitHub repository. It runs with `npx`, so you need Node.js. In the root of the checkout:

```bash
npx skills install -a claude-code
```

This copies the skills into `.claude/skills` (and the Terraform skill into `.agents/skills`, linked from `.claude/skills`). Both folders are in `.gitignore`. `npx skills install --dry-run -a claude-code` shows what it would install. Restart Claude Code afterwards, so that it loads the skills.

| Skill | Source | Used for |
|---|---|---|
| `write-content` | `ansible-community/ai-forge` | Writing a new role's tasks, defaults, and `argument_specs`, and improving them, to Red Hat CoP good practices |
| `write-content-tests` | `ansible-community/ai-forge` | Molecule tests for a role |
| `write-module`, `write-module-tests` | `ansible-community/ai-forge` | A custom module, when a role needs one |
| `ansible-zen` | `ansible-community/ai-forge` | Reviewing a role for simplicity and readability |
| `terraform-skill` | `antonbabenko/terraform-skill` | Work on the generated Terraform |

To add a skill for everyone, add it with `npx skills add <owner>/<repo> -s <skill> -a claude-code`, and commit the changed `skills-lock.json`, not the installed files. The Ansible AI forge keeps its skills in subfolders, so add `--full-depth` for it, for example `npx skills add ansible-community/ai-forge --full-depth -s ansible-zen -a claude-code`. `npx skills update` moves the skills to the latest commit of their repositories, and also updates the lock file.

The AI forge also has Claude Code commands, such as `ansible-scaffold-role` and `ansible-cop-review`. The `skills` CLI doesn't install commands, and Attack Range doesn't need them: `CLAUDE.md` gives the role layout, and the agent checks roles with `write-content` and `ansible-lint`.

## How the agent works

`CLAUDE.md` tells the agent to follow these steps:

1. **Clarify the lab.** It asks for the provider, the servers and their operating systems, the software on each server, the logs to send to Splunk, and the attacks the lab should support, but only for what it can't infer.
2. **Start from the closest bundled template**, and keep its network, its Splunk server, and the Windows bootstrap.
3. **Choose a role for each piece of software**, in this order:
   1. a bundled role from `ansible_roles/`
   2. a role from Ansible Galaxy, found with the MCP server, either a collection role or a standalone role. The agent compares fit, supported platforms, maintenance, downloads, and documentation grade, and tells you which candidates it found and why it picked one.
   3. a new role in `ansible_roles/attack_range_<name>/`, written with the `write-content` skill, with a README, `defaults`, `meta/main.yml`, and `meta/argument_specs.yml`
4. **Write the documents**, one file per document, named `<name>.<kind>.<provider>.yaml`.
5. **Validate** the template offline, the same way `build` loads it, and fix every error. New roles are checked with `ansible-lint`.
6. **Document** the template in [templates.md](templates.md), and any new role in [ansible-roles.md](ansible-roles.md).
7. **Report what it couldn't verify**, such as a Galaxy role it hasn't seen run, a marketplace image that needs a subscription, or a licensed package you must put in `apps/`.

The agent doesn't run `attack-range build`, which creates cloud resources that cost money, unless you ask it to.

## Write a good request

Say what the lab is for, and give the agent the details you care about:

- the provider: `aws`, `azure`, or `gcp`
- the servers, their operating systems, and the software they run
- versions that matter, such as a vulnerable release
- the attacks or detections the lab should support
- what must stay private. For example: "Don't give the vulnerable server a public address."

A threat report is also a good input. The agent reads it, lists the hosts and software it mentions, and maps them onto servers and roles. Examples:

```text
Build a new AWS template with a domain controller, a Windows file server, and an
Ubuntu 22.04 web server running nginx. Send the nginx logs to Splunk.
```

```text
Build a new cyber range in AWS for the following report that it contains the same
infrastructure and software mentioned in this report:
https://thedfirreport.com/2026/12/14/crushftp-exploit-leads-to-data-exfiltration-and-inc-ransomware/
```

## Example: a lab from a DFIR report

The second request above produced [`aws/ar_aws_dfir_lab_crushftp_inc`](../templates/aws/ar_aws_dfir_lab_crushftp_inc). The agent:

1. read the report and listed the victim environment: a CrushFTP server exploited through CVE-2025-54309, domain controllers, file servers, a Veeam backup server, workstations with Chrome, and a Hyper-V host
2. started from `ar_aws_dfir_lab_apache_active_mq`, the closest bundled template, which already had a domain, a Veeam server, and Kali
3. reused the bundled roles for Splunk, Windows logging, the domain controller, the domain join, Veeam, and Guacamole
4. found no CrushFTP role on Galaxy, either standalone or in a collection, and wrote [`attack_range_crushftp`](../ansible_roles/attack_range_crushftp)
5. found only an unmaintained share role on Galaxy, and wrote [`attack_range_file_server`](../ansible_roles/attack_range_file_server) to create the share the actor exfiltrated with restic
6. added a package list to `attack_range_windows`, to install Chrome on the workstation and 7-Zip on the domain controller
7. validated the template, linted both roles, and updated the docs

The agent also made decisions that you should review in every generated template:

- **It kept the vulnerable server private.** In the report, CrushFTP faced the internet. The agent put it on the private segment and used Kali, inside the range, as the attacker, so that real attackers can't reach a deliberately vulnerable server.
- **It simplified the environment where the cloud or the bundled roles fall short.** The lab has one domain controller instead of four, and no Hyper-V host, because nested Hyper-V needs bare-metal instances.
- **It listed what it couldn't verify.** CrushFTP serves only its patched build, so you must put an older build in `apps/`. Several details of the CrushFTP install were assumptions, because CrushFTP doesn't document a scripted Windows install.

## Review before you build

Treat the result as a draft that has passed validation, not as a tested lab:

- **Read the agent's summary**, especially its list of what it couldn't verify.
- **Push new or changed roles.** Templates clone roles from the `repository` and `revision` they name, such as `splunk/attack_range` at `ar_v6`. A role that exists only in your checkout doesn't run until you push it to that branch or to your fork.
- **Check exposure.** Look at every interface with `public: true`, and at the filters on internet segments. Restrict the [perimeter](networking.md#the-perimeter) to your own address.
- **Check the roles' variables** against their READMEs. Validation checks the documents, not whether a role exists or accepts the variables the template sets.
- **Provide licensed or vulnerable packages** in `apps/`, and accept marketplace terms, as the summary says.
- **Build once, and fix what fails.** Run `attack-range build <template>`, and give the agent the failing task's log from the [command logs](concepts.md#command-logs) to fix it.

## Related pages

- [Templates](templates.md): writing a template by hand, and the bundled templates
- [Ansible roles](ansible-roles.md): the bundled roles and their variables
- [Template reference](reference/README.md): every field of every kind
- [Develop](development.md): working on roles and on Attack Range itself
