[Docs](README.md)

# Contributing to Attack Range

Thank you for helping improve Attack Range. Bug reports, templates, Ansible roles, documentation fixes, and code are all welcome.

## Before you start

- **Discuss larger changes first.** Open a [GitHub issue](https://github.com/splunk/attack_range/issues) or ask in [#security-research](https://splunk-usergroups.slack.com/archives/C1S5BEF38) on the Splunk user groups Slack, so we can agree on the approach before you write the code.
- **Contributor License Agreement.** We can accept pull requests from Splunk employees and from people who have signed the contribution agreement [for individuals](https://www.splunk.com/goto/individualcontributions) or [for organizations](https://www.splunk.com/goto/contributions).
- **Code of conduct.** Be respectful and constructive in issues, reviews, and chat.

## Reporting a bug

Include:

- your operating system, and whether you run Attack Range with Docker or with `uv`
- the provider (AWS, Azure, GCP, or VMware) and the template you built
- the command or web console action, and what you expected
- the end of the command log from `~/.attack_range/ranges/<id>/logs/`. Remove addresses, account ids, and passwords before you post it.

## Making a change

1. Fork the repository and create a branch from `develop`:

   ```bash
   git clone git@github.com:<you>/attack_range.git
   cd attack_range
   git checkout -b my-change develop
   ```

2. Set up the project and the pre-commit hook:

   ```bash
   uv sync
   git config core.hooksPath hooks
   ```

3. Make your change and add tests for it. Run the tests:

   ```bash
   uv run pytest -m "not e2e"
   ```

   For changes to the web console, also run `npm run build` in `web/`.

4. Update the documentation in `docs/` when the change affects users. See [Develop](development.md) for the code layout and how to write docs.

5. Push the branch and open a pull request against `develop`.

## What we look for in a review

- The change does one thing, and the pull request description says what and why.
- New behavior has tests. Template and document changes come with a `terraform validate`-able render or a test in `tests/`.
- Templates don't contain account-specific values, such as subscription ids or image ids. List such fields in `commit-replacements.yaml` instead.
- New Ansible roles have a README, `defaults/main.yml` with every variable, and `meta/main.yml`.
- Documentation uses plain language and matches what the code does.

At least one maintainer approval is needed before a pull request is merged.

## Maintainers

- Patrick Bareiß
- Jose Hernandez
- Bhavin Patel
