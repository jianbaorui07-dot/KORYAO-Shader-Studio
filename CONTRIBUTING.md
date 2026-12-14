# Contributing

Use Python 3.10 or newer. Run:

    python -m unittest discover -s tests -v
    python examples/generate_demo.py > demo.jsonl
    python tools/catalog.py check demo.jsonl

Include regression tests for behavior changes and a minimal invented example. Never upload user data, access credentials, historical research collections or third-party artwork. Update the provenance register when adding a file. Check the CI result on the exact commit before release. Report a reproducible defect with the Python version, expected behavior and actual behavior.
