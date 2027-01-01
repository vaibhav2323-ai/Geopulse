# Documentation

| Folder | Content |
|---|---|
| [`architecture/`](architecture/ARCHITECTURE.md) | [Architecture](architecture/ARCHITECTURE.md), [data workflow](architecture/DATA_WORKFLOW.md), [Change Event](architecture/CHANGE_EVENT.md), [database](architecture/DATABASE.md), [modules](architecture/MODULES.md), [design assessment before version 1.1](architecture/DESIGN_ASSESSMENT.md) |
| `setup/` | [Configuration](setup/CONFIGURATION.md), [deployment](setup/DEPLOYMENT_GUIDE.md), [when something is wrong](setup/INCIDENT_RESPONSE.md), [staging server and test with real people](setup/STAGING_AND_USER_TEST.md), [Google Cloud](setup/GOOGLE_CLOUD_SETUP.md), [Oracle Cloud](setup/ORACLE_SETUP.md) |
| `guide/` | [User guide](guide/USER_GUIDE.md), [glossary](guide/GLOSSARY.md) (generated) |
| `api/` | [API reference](api/API_REFERENCE.md) (generated from the running code) |
| [`research/`](research/README.md) | [Overview](research/README.md), [linking study](research/LINKING_STUDY.md), [platform results](research/PLATFORM_RESULTS.md) (generated), **[what 1.4 changed and measured](research/RELEASE_1_4_RESULTS.md)**, [the same for 1.3](research/RELEASE_1_3_RESULTS.md), [data sources](research/DATA_SOURCES.md), [limitations](research/LIMITATIONS.md) |
| `reports/` | **[Engineering report of version 1.6](reports/V1_6_REPORT.md)**, [audit before it](reports/V1_6_AUDIT.md), [threat model](reports/V1_6_THREAT_MODEL.md), [Check of version 1.2.0](reports/VERIFICATION_1_2.md), [platform report of version 1.2.0](reports/PLATFORM_REPORT.md), [Security and privacy audit](reports/SECURITY_AUDIT.md), [security design](reports/SECURITY.md), [verification report](reports/VERIFICATION_REPORT.md), [final audit](reports/FINAL_AUDIT.md), [test report of version 1.1.0](reports/TEST_REPORT.md), [excluded files](reports/EXCLUDED_FILES.md) |
| [`screenshots/`](screenshots/README.md) | Pictures of the application |
| [`AI_MODELS.md`](AI_MODELS.md) | The AI models that are part of GeoPulse |
| [`LICENSING.md`](LICENSING.md) | State of the licence question |

Generated files are written by `python scripts/generate_reference_docs.py` (glossary, API) and `experiments/platform/make_results.py` (platform results, tables). Change their sources, not the files.
