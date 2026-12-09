# Releasing (forge is home)

The version commit is made on the forge main, never by a GitHub workflow.
GitHub `publish.yml` only publishes the version already on main, started by hand (workflow_dispatch).

1. On the forge, merge the work to main. Move the notes under `## Unreleased` in `src/fx_alfred/CHANGELOG.md` to a new `## vX.Y.Z (YYYY-MM-DD)` heading.
2. In a clean clone of forge main, run: `pip install "python-semantic-release==9.*"` then `semantic-release version --no-push --no-vcs-release --no-changelog`. It bumps `pyproject.toml`, commits and tags locally.
3. Push the bump commit and tag to forge main (PR or direct, as the forge rules allow). The forge push mirror copies main to GitHub.
4. When GitHub main shows the bump commit, start `Publish to PyPI` by hand (Actions > Publish to PyPI > Run workflow, branch main).
