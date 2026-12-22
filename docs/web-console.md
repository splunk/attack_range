[Docs](README.md)

# Web console

The web console runs on <http://localhost:8080> when you start Attack Range with Docker. Log in with the user name and password you set with `init`. The console talks to the [API](api.md), so everything you do here also works from the CLI.

## Dashboard

Counts ranges by state (ready, in progress, needs attention) and by provider. It also links to the templates, so you can start a build from there.

## Templates

**Templates** lists two groups:

- **Shipped with Attack Range**: the folders under `templates/<provider>/<name>`, named `provider/name`, for example `aws/ar_aws_splunk_windows`.
- **Saved on this machine**: templates you saved in the console. They are stored in `~/.attack_range/templates/<name>/`.

A template page shows its network, its servers, and its files. **Build a range from this** opens the build form with the template selected.

**Save a template** creates a new template. You can start from a copy of an existing one, edit its config files (YAML or JSON) and startup scripts in the browser, or upload files. Saved template names are unique.

## Building a range

The build form asks for:

| Field | Meaning |
|---|---|
| Template | A bundled template or one saved on the Templates page. Ranges are only built from templates. |
| Provider | Needed only when the template has bindings for more than one provider |
| Range name | Optional. Defaults to the template's network name. |
| Who can reach the lab | The [perimeter](networking.md#the-perimeter): addresses that may connect to the internet-facing segment |
| Terraform state (advanced) | Remote (S3, Azure Blob Storage, or Cloud Storage) or local, in the range folder |
| Field replacements (advanced) | `NAME.PATH=VALUE` lines, the same as [`--set`](cli.md#replacing-fields-with---set) |

A summary shows the region and servers the template will create. When the build starts, the console opens the range page.

## The range page

The range page refreshes every few seconds while something is running.

**Connect the VPN to continue the build.** On AWS, Azure, and GCP the build stops in `wait_for_vpn`. The page shows the WireGuard client configuration with a copy button. Import it into the WireGuard app, turn the tunnel on, and press **Continue**.

The page has five tabs:

| Tab | What it shows and does |
|---|---|
| Overview | Range details, servers and their addresses, your WireGuard configuration, and the Services, Perimeter, and Shared access cards described below |
| Adversary Simulation | Run Atomic Red Team on a server. See [Adversary simulation](#adversary-simulation) below. |
| Export | Search the range's Splunk server and download the raw events. See [Exporting events](#exporting-events) below. |
| Provisioning | The result of each server's last Ansible run, role by role. Select servers and run their roles again. |
| Activity | The state history and every command's log. A running log is followed as it grows. |
| Configuration | The range's config files |

The cards on the Overview tab:

- **Services** lists links and logins for what the servers declare, such as Splunk Web, Guacamole, or RDP. A private address works only while the VPN is connected.
- **Perimeter** sets who can reach the lab. Applying a change runs a range update. Servers are not provisioned again.
- **Shared access** gives someone their own WireGuard configuration, or revokes it. See [Sharing a range](sharing.md).

### Adversary simulation

The **Adversary Simulation** tab runs [Atomic Red Team](https://github.com/redcanaryco/atomic-red-team) on one server of a range that is `built` or `build_failed`. It uses the `attack_range_atomic_red_team` role, which installs Atomic Red Team on the server the first time.

- Choose the target server, then enter a **MITRE ATT&CK technique** (for example `T1059.003`), or press **Browse** to pick one from the atomics explorer, filtered to the server's platform. The tab reads the technique from the atomic-red-team repository and shows its name and its description from MITRE ATT&CK, with links to attack.mitre.org and to its atomics.
- Below the summary, every atomic test of the technique is listed with its platforms, executor, and whether it needs admin rights. Expand a test to read its description, GUID, and input arguments with their defaults. The tests that run on the target server's platform are selected. Clear the ones you do not want, or use **Select all** / **Select none**. Each selected test runs on its own, with its own result.
- **Optional settings**: the atomic-red-team repository and branch the atomics come from, and input arguments passed to `Invoke-AtomicTest -InputArgs`. The argument name field suggests the input arguments of the selected tests and shows their defaults. A fork must keep the repository name `atomic-red-team`, and the branch name cannot contain `/`. Choosing another source installs the atomics folder again.
- Each atomic test stops after 5 minutes. Prerequisites run before the test and cleanup runs after it.

While a run is going, the tab follows its output live. When it ends, each technique shows the atomic tests that ran with their exit codes and outcomes, the errors found in the output, and the output of the execution, its errors, the prerequisites, and the cleanup.

An exit code of 0 does not prove that a test worked. A PowerShell test keeps going after an error such as a failed download or an unknown cmdlet, and still exits 0. So the tab also reads each test's output for PowerShell error records, `command not found`, `Permission denied`, and similar shell errors, and for prerequisites that could not be met. Each test gets one of these outcomes:

| Outcome | Meaning |
|---|---|
| Succeeded | Exit code 0 and no errors in the output |
| Errors in output | Exit code 0, but the test or its prerequisites printed errors. Often a download the target could not reach, or a missing prerequisite. |
| Failed | A non-zero exit code |
| Timed out | The test ran longer than 5 minutes |
| Not run | Invoke-AtomicTest ran no test, for example because no test fits the server's platform |

The simulation succeeds only when every test succeeds. Errors printed during cleanup are listed but do not change the outcome. Some atomics print an error on purpose, so read the errors before you rely on the outcome. **Ansible log** opens the run's full log on the Activity tab. While a simulation runs the range is `simulation`, and the state history records it. When the last running simulation ends, the range returns to `built` or `build_failed`, as it was before. A server runs one simulation at a time, and other servers of the range can run their own meanwhile.

### Exporting events

The **Export** tab runs a Splunk search on a range that is `built` or `build_failed` and returns the raw text (`_raw`) of each event. Enter the SPL, the earliest and latest time (Splunk time modifiers such as `-1h`, `-24h`, or `-7d@d`), and the most events to export, up to 50,000. A leading `search` is added unless the query starts with `search` or `|`.

The search runs on the management API (port 8089) of the server with the `splunk` Ansible role, with the user name and password of that server's Splunk service. On AWS, Azure, and GCP the WireGuard tunnel must be connected. The first events are previewed, and **Download raw logs** saves all of them as a `.log` file, one event per line. The same export is available as `POST /ranges/{range_id}/splunk/export`.

## Exploring atomics

The **Atomics** page in the sidebar lists every MITRE ATT&CK technique that has Atomic Red Team tests, grouped by tactic in kill-chain order. It reads the atomic-red-team index from GitHub; enter another repository and branch and press **Load** to explore a fork.

- Search by technique id, technique name, atomic test name, or GUID.
- Narrow the list to one tactic, or to the tests that run on Windows, Linux, or macOS.
- Select a technique to read its MITRE ATT&CK description and its atomic tests, with their platforms, executor, input arguments, and GUIDs.

The same explorer opens from **Browse** on the Adversary Simulation tab. There, **Use in simulation** puts the selected technique in the form.

Actions at the top of the page:

- **Update range** adds, changes, or deletes config files and applies the result, like [`update`](cli.md#update).
- **Stop** ends a running build, update, share, provision, or destroy, like [`stop`](cli.md#stop).
- **Destroy** removes the range. The range moves to `destroying`, then disappears, or ends in `destroy_failed`.

## Images

The **Images** page uploads disk images to Azure and lists the images already uploaded. Drop a `.vhd` or `.vhd.bz2` file on the page and choose the region, OS, and generation. The file is sent to the API in parts. Keep the page open while it is sent. An interrupted transfer of the same file resumes where it stopped. The Azure upload then runs in the background, and its log appears under **Activity**. See [Custom images](images.md).

## Settings

**Settings** replaces your user name, password, and API key, like [`init`](cli.md#init). This browser then signs in with the new values.
