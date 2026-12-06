# Marketplace catalog submission

The [Home Assistant Marketplace and HACS share the `hacs/default` catalog](https://contributors.home-assistant.io/marketplace/guides/catalog/). Adding the repository from the README badge works before listing; it requires a GitHub connection. Listing makes the repository searchable without a custom link or a GitHub connection. Existing custom installations are recognized automatically.

When the repository owner is ready to submit:

1. Verify the repository, stable releases, and published docs are publicly accessible. Confirm GitHub has a repository description, topics, and Issues enabled. The project already ships `hacs.json`, the integration manifest, and brand icons.
2. Run the project's [CI workflow](../.github/workflows/ci.yml) and confirm both **HACS validation** (with no ignored checks) and **hassfest** pass. Publish a full stable GitHub release after both checks pass; a tag alone is insufficient.
3. On a clean Home Assistant instance, test the README badge, installation, controller creation, and attaching a light. Also verify the documented Marketplace update and uninstall paths.
4. As the owner or a major contributor, fork [`hacs/default`](https://github.com/hacs/default) under your personal account. Branch from `master` and add `protyposis/ha-adaptive-lighting-redux` in alphabetical order to the `integration` JSON list.
5. Open an editable PR from your branch. Complete the template with the latest release and links to the passing HACS and hassfest jobs. Don't request individual reviewers. If maintainers move the PR to draft, fix the reported issues and mark it ready again.
