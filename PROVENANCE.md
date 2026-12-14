# Provenance and exclusion register

Scope: the legacy metadata utility retained on `main`, based on the December 14, 2026 source tree. The December 15 README presents KORYAO Shader Studio and links to the separate `skills/glsl-studio` implementation, the original GLSL backup branch, and its release archives. Those branches and archives retain their own licenses, credit files and third-party notices; this register does not extend the legacy utility's MIT license to them. The README links to attributed upstream preview images; no preview image files are stored on `main`. The earlier research repository is not modified. This register does not certify rights over historical content or assert that earlier commits have been erased.

## Included files — complete allowlist

| Path | Origin | Rights / scope |
| --- | --- | --- |
| .github/workflows/ci.yml | AI-assisted original CI configuration written for this revision | MIT for configuration; external GitHub Actions are not vendored |
| .gitignore | New local development configuration | MIT |
| README.md | AI-assisted project landing page with attributed links to the GLSL project and preview images | MIT for original documentation text; linked upstream assets retain their own terms |
| LICENSE | Standard MIT license text; project code permission | MIT; no third-party content relicensing |
| PROVENANCE.md | Newly authored audit register | MIT |
| PUBLICATION_POLICY.md | Newly authored publication rules | MIT |
| CONTRIBUTING.md | Newly authored development guidelines | MIT |
| CHANGELOG.md | Newly authored factual development log | MIT |
| tools/catalog.py | AI-assisted new implementation for maintainer; standard library only | MIT, current code |
| tests/test_catalog.py | AI-assisted new tests; invented fixtures only | MIT |
| examples/generate_demo.py | AI-assisted new generator; entirely invented records | MIT |

No file is represented as pre-existing personally handwritten code. The Python standard library is supplied by the user's Python installation under its own terms. CI uses external GitHub-hosted actions/checkout and actions/setup-python; their source is not distributed in this repository and their own licenses remain in force. No dependency source, model weights, private credentials, or third-party dataset is vendored.

## Excluded from the current HI tree

Predecessor release branch snapshot: 34352a3d40b642607bd13b63594e9c0e518017ac. The previous record labels are not independent item-level rights evidence. Instead of asserting unverified CC0 status, all real reference data and images are excluded:

| Previous path | Count | Reason |
| --- | ---: | --- |
| catalog/cleveland.jsonl | 170 records | Third-party metadata; individual rights not independently established |
| catalog/open-doodles.jsonl | 33 records | Third-party asset references; not required for code |
| catalog/open-peeps.jsonl | 108 records | Third-party asset references; not required for code |
| catalog/sources.json | 3 source entries | Source registry no longer distributed; previous main had 25 entries |
| previews/cleveland/ | 24 JPEG files | Third-party image bytes; no reliance on prior rights labels |
| GALLERY.md | 1 file | Third-party artwork references |
| LICENSE-CODE | 1 file | Superseded by root LICENSE with explicit current-tree scope in README |
| Previous CLI, tests and project docs | Replaced | New user-supplied-input implementation; previous bundled-data assumptions removed |

Individual excluded preview filenames: 102578.jpg, 109245.jpg, 110180.jpg, 117032.jpg, 125104.jpg, 127571.jpg, 128391.jpg, 131819.jpg, 135299.jpg, 135382.jpg, 135428.jpg, 137259.jpg, 138359.jpg, 138464.jpg, 140408.jpg, 141639.jpg, 148758.jpg, 150389.jpg, 151904.jpg, 160885.jpg, 92937.jpg, 93014.jpg, 94979.jpg, 98268.jpg.

Retained items from the excluded legacy collections in the `main` file tree: **zero**. Therefore no positive item-level CC0 assertions are made for that legacy utility. Exclusion is not a determination that an upstream work is unlawful to use.

## Original research repository

No files, branches, commit objects, Releases, archives, or credentials are imported from the separate research repository in this revision. Its catalog, previews, state, intake, skills, collection scripts, requirements, legacy tests, workflows, old source registry, data branches, and release attachments remain outside this current code tree.

## History limitation

HI is an existing public repository; earlier commits and reachable objects still exist. Removing paths from the current tree does not erase them. This revision does **not** meet a requirement for a brand-new repository with a single fresh root commit. Use an independently initialized new repository for that requirement. Do not describe HI as having clean historical objects.

## Maintenance checks

CI checks the current source tree and synthetic inputs. Test success establishes behavior and structural checks, not legal clearance or program eligibility. The exact CI result should be verified on GitHub for the commit being evaluated.
