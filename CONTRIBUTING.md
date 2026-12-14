# Contributing to HI

Thanks for helping improve the public visual reference catalog.

## Development

Use Python 3.10 or newer. The utility uses the standard library only.

    python -m unittest discover -s tests -v
    python tools/catalog.py check
    python tools/catalog.py stats

For code changes, include a regression test and explain how to reproduce the issue. CI is configured to check four Python versions on pushes and pull requests.

## Catalog changes

- Keep existing source URLs and attribution. Consult [the publication scope](PUBLICATION_POLICY.md).
- Include a publisher reference supporting the proposed record or correction.
- Keep JSONL records within the supported field sets. Do not add unlisted datasets or upload third-party assets without appropriate rights.
- Museum preview changes require item-level provenance evidence, not just a CC0 label.
- Use the check command before opening a pull request. It checks structure, not legal clearance.

## Reporting issues

Include the command, Python version, expected behavior, actual behavior and a minimal reproducible example. For content issues, include the source URL and record identifier. Avoid sending personal data or secrets.

## Review and release

Maintainers review code, test results and applicable source evidence before merging. Record material changes in the changelog. No release or adoption claims should be made without supporting evidence.
