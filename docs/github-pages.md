# GitHub Pages deployment

The `gh-pages` branch stores the built docs and PR previews. The release, docs
preview, and preview sweep workflows request a deployment after updating that
branch. **Publish GitHub Pages** runs from `main` and deploys a snapshot of the
whole branch, so stable docs and existing previews keep their URLs.

## Switch from branch publishing

After the workflow is on `main`:

1. In **Settings → Environments → github-pages**, allow the `main` branch to
   deploy. The legacy branch rule allows only `gh-pages`.
2. In **Settings → Pages → Build and deployment**, set **Source** to
   **GitHub Actions**. This switches off the generated `pages-build-deployment`
   workflow.
3. Run **Publish GitHub Pages** from `main` and verify the stable docs and an
   active PR preview. Once verified, remove the old `gh-pages` environment
   rule.

To republish the latest snapshot after a failed deployment, rerun
**Publish GitHub Pages** from `main`.
