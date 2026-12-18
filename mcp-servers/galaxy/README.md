# galaxy-mcp

An MCP server for exploring [Ansible Galaxy](https://galaxy.ansible.com) collections, modules, and roles. It finds both kinds of role on Galaxy: roles inside collections (`namespace.collection.role`) and standalone roles (`namespace.role`, such as `geerlingguy.docker`). It reads the public Galaxy API, so no credentials are needed.

## Tools

| Tool | Purpose |
|---|---|
| `search_collections(keywords, namespace?, limit?, offset?, include_deprecated?)` | Searches Galaxy for collections by keyword. Each result includes the FQCN, latest version, description, tags, and content counts. |
| `get_collection_modules(collection, version?)` | Lists every module in a collection, with its short description. |
| `get_collection_roles(collection, version?)` | Lists every role in a collection, with its description. |
| `get_module_spec(module, collection?, version?)` | Returns the module's full contract: inputs (type, required, default, choices, aliases, suboptions), outputs (RETURN, nested `contains`), attributes, requirements, notes, and examples. |
| `get_role_spec(role, collection?, version?)` | Returns the role's contract: `argument_specs` entry points and their inputs, `defaults`, defaults missing from `argument_specs`, dependencies, platforms, the facts the role sets with `set_fact` (its de facto outputs), and the README. |
| `search_roles(keywords, namespace?, limit?, page?, order_by?)` | Searches Galaxy for standalone roles, the kind `ansible-galaxy install namespace.role` installs. Every word in `keywords` must match the role's name, description, or tags. Results are sorted by downloads (or `name`, `updated`). Each result includes the role name, description, downloads, latest version, tags, dependencies, and GitHub repository. |
| `get_standalone_role_spec(role, version?)` | Returns a standalone role's contract, in the same shape as `get_role_spec`, plus a documentation grade, its repository, and the `ansible-galaxy install` line and `requirements.yml` entry pinned to the version. |
| `grade_collection(collection, version?)` | Grades the collection's documentation from A to F. The result includes a per-area breakdown and the modules and roles that most need work. |

Every `version` argument is optional and defaults to the latest release. Modules and collection roles take either a full FQCN (`community.docker.docker_container`) or a bare name plus `collection`. Standalone roles take `namespace.role`.

### Where the data comes from

- Search results and content listings come from the Galaxy search and collection-version endpoints.
- Module specs come from the collection's `docs-blob`, which galaxy-importer builds at import time.
- Standalone roles come from the legacy v1 API (`/api/v1/roles/`), which `ansible-galaxy install` uses too. Their files come from the GitHub archive of the release (or of the recorded commit when a role has no releases), the same archive `ansible-galaxy install` downloads. The server reads it in memory, only from `github.com`, and applies the same size limit.
- Galaxy does not expose role argument specs, so role specs come from the collection tarball. The server downloads it, reads only `roles/*/meta`, `defaults`, `tasks`, and the README files in memory, and never extracts anything to disk. Tarballs larger than 100 MiB are refused; change the limit with `GALAXY_MCP_MAX_ARTIFACT_BYTES`.

### Grading rubric

| Area | Weight | What is checked |
|---|---|---|
| Collection metadata | 20% | README (30 points), description (15), repository URL (15), documentation URL (10), issues URL (10), license (10), tags (5), CHANGELOG (5) |
| Modules and roles | 80% | The average score across all modules and roles |

**Each module** scores out of 100: short_description (10), description (15), author (5), EXAMPLES (20), RETURN (15), attributes (5), the share of options with a description (15), the share of options with a type (10), and the share of return values with a description (5).

**Each role** (in a collection, or standalone in `get_standalone_role_spec`) scores out of 100: README (30), meta description (10), `argument_specs` present (30), the share of options with a description (10), the share of options with a type (5), and the share of defaults covered by `argument_specs` (15).

**Letter grades:** A is 90 or more, B is 80 or more, C is 70 or more, D is 60 or more, and F is anything lower.

## Running the server

The server is registered for this project in [`../../.mcp.json`](../../.mcp.json) as `ansible-galaxy`. Claude Code launches it with uv:

```bash
uv run --directory mcp-servers/galaxy galaxy-mcp
```

To use a different Galaxy instance, such as a private Automation Hub, set `GALAXY_URL`.

## Development

```bash
cd mcp-servers/galaxy
uv sync
uv run pytest
```

The unit tests run offline.
