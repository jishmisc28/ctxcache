# Governance

## Conflict of interest

This suite was started by the authors of ctxcache, who also wrote every current case and label, and the judge. A suite like that tends to favour its authors' tool, even with good intentions. What we do about it:

- The held-out cases were committed after the tool was frozen, and the first run is the one published. The commits show the order.
- Results where another tool wins are shown as clearly as the rest.
- Raw receipts are published, so anyone can recount.
- There is no overall score, because choosing the weights would be choosing the winner.

None of this replaces outside review. No outsider has reviewed the suite yet.

## Rules

1. **Cases come before scores.** A case is reviewed and merged before any result on it is published.
2. **A label needs a reason.** Every case links to provider documentation or a public bug.
3. **A case is not changed to help a tool.** A wrong label is fixed in public, its version number goes up, and every tool is rerun.
4. **Held-out sets are used once.** Tools are frozen by commit, cases are committed next, then comes the run. The first run is the result.
5. **Maintainers may answer.** A tool's maintainers can correct their adapter, or add a note beside their result. A disagreement is published, not settled by us.
6. **Authors do not judge alone.** A case on which ctxcache and another tool disagree needs a reviewer who works on neither. We have no such reviewer yet, so today every label is ours alone.
7. **Failures stay in.** Errors, unsupported cases, and unknowns are counted and shown.

## Becoming a reviewer

Label five cases without seeing ours. If we disagree, we talk it through in the issue. Reviewers who maintain a tool do not review cases about it.

## Versions

The corpus has its own version. A new case raises the minor number, and a changed label raises the major number. Results name the corpus version and its hash.

## Archiving

At each corpus release: tag it, archive the tag on Zenodo, and put the DOI in `CITATION.cff`. **No DOI has been issued for this suite.** The DOI in the main repository belongs to an older ctxcache report.
