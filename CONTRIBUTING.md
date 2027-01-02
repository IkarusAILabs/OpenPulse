# Contributing to OpenPulse

Thank you for helping. OpenPulse tells people whether a dependency is affected, so a wrong answer given with confidence is the worst bug we can ship. Most of the rules below follow from that.

## What OpenPulse does, and what it does not claim

OpenPulse collects cited evidence for decisions about dependencies, before and after you install them. It does not analyse code for malicious behaviour, and it never says that a package is safe. No independent evaluation has been carried out yet. See [Known limits](README.md#known-limits).

## Ways to take part

| You are… | You could… |
|---|---|
| **A developer** | Take a [`good first issue`](https://github.com/IkarusAILabs/OpenPulse/labels/good%20first%20issue) |
| **A security researcher** | Look for an input that makes OpenPulse wrong with confidence, and report it privately |
| **An academic researcher** | [Review the rules or a protocol](https://github.com/IkarusAILabs/OpenPulse/issues/485), or run the open evaluation with your own team |
| **A tester** | [Check packages that you know well](https://github.com/IkarusAILabs/OpenPulse/issues/486) |
| **A technical writer** | Improve a guide that confused you |
| **A practitioner** | Tell us which upstream change hurt you, and how you found out |

| You want to… | Go to |
|---|---|
| Ask a technical question | [Discussions, Q&A](https://github.com/IkarusAILabs/OpenPulse/discussions/categories/q-a) |
| Discuss a research idea | [Discussions, Ideas](https://github.com/IkarusAILabs/OpenPulse/discussions/categories/ideas), for example [an independent benchmark for dependency trust](https://github.com/IkarusAILabs/OpenPulse/discussions/484). Once it is concrete, use the *Research contribution* form |
| Report a bug or a wrong result | The [issue forms](https://github.com/IkarusAILabs/OpenPulse/issues/new/choose) |
| Report a test or a reproduction | The *Independent evaluation result* form |

OpenPulse is part of the [Ikarus Open Research Community](https://github.com/IkarusAILabs/SafeAI/blob/main/docs/community/README.md), which has shared [governance rules](https://github.com/IkarusAILabs/SafeAI/blob/main/docs/community/GOVERNANCE.md) on credit, conflicts of interest and decisions.

## Before you start

- **Small fix or a labelled issue:** open a pull request directly. Good places to start are labelled [`good first issue`](https://github.com/IkarusAILabs/OpenPulse/labels/good%20first%20issue).
- **Ask first in an issue** if your change alters what a verdict means, adds a runtime dependency, changes a published schema in a way that is not purely additive, or renames a package.
- **Security problems:** report them privately, as described in [SECURITY.md](SECURITY.md). Never open a public issue for them.

## Set up

You need Python 3.10 or later.

```bash
git clone https://github.com/<your-username>/OpenPulse.git   # your fork
cd OpenPulse
pip install -e ".[dev]"
ruff check .   # must pass
pytest -q      # must pass; needs no network
```

## What reviewers look for

- **Unknown stays unknown.** A failed request, a skipped package or a file that cannot be read never becomes "not affected" or "no dependencies".
- **Every event has a source:** a source URL, a fetch date and a confidence. `UNVERIFIED` can never lead to `ACTION`.
- **Tests run offline,** and at least one fails without your change.
- **Test where users meet it:** through the command line or MCP, not only by calling the inner function.
- **One topic per pull request.** If an expected result ("golden") changes, say which one and why.

The [Contributing section of the README](README.md#contributing) explains how to add a collector, an analyst rule, a project or a trust check.

## Sign off your commits

Add `-s` when you commit:

```bash
git commit -s -m "fix(osv): keep every version an advisory lists"
```

This adds a `Signed-off-by` line with your name and email. With it you confirm the [Developer Certificate of Origin](https://developercertificate.org/): in short, that you wrote the change or have the right to submit it under the [Apache-2.0 licence](LICENSE). You keep the copyright to your work. The line is public and stays in the project history.

Forgot it? Before the change is merged, run `git commit --amend -s --no-edit` for the last commit, or `git rebase --signoff origin/main` for a whole branch, then `git push --force-with-lease`.

## Using AI tools

You may use them. You are still the author: read and understand every line, run the tests yourself, and do not submit sources, results or reviews that you have not checked. An AI review does not count as a review by a person.

## Conduct

Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).
