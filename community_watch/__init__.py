"""Community Watch: a read-only pilot over a curated list of repositories.

An orchestration layer over the existing OpenPulse engine (decision 26,
``docs/community-watch/``). It reads a candidate list a person curated,
runs each repository through the same path as ``check --github-repo``
(``core.github_reader`` -> ``core.discovery`` -> ``core.risk.check``),
keeps one finding record per (repository, fact) across runs, checks
whether the target project already knows about each finding, and writes
a private review report.

It never writes to GitHub: the only client here (``community_watch.github``)
has no method that sends anything but GET. Nothing in ``core/`` imports this
package, so no existing command, contract or default changes.
"""
