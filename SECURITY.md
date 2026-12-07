# Security and privacy

## Reporting

Report a vulnerability, or a credential or personal detail found in this
repository, privately through GitHub's
[security advisories](https://github.com/open-experiments/agent-school/security/advisories/new).
Do not open a public issue for it.

## Rules for contributors

1. **No credentials in the repo, ever.** Keys, tokens, passwords, kubeconfigs,
   certificates and private keys come from environment variables or
   Kubernetes Secrets at run time. Examples use placeholders
   (`sk-replace-me`), as in [`.env.example`](./101-noc-assistant/.env.example).
2. **No personal data.** No personal e-mail addresses, home-network IPs or
   machine names, and no learner data. Student credentials are generated at
   run time and gitignored.
3. **No AI-assistant workspaces or attributions.** `.claude/`, `CLAUDE.md`
   and assistant output folders stay local; commits carry no
   assistant co-author or session lines.
4. **Captured evidence is scrubbed.** Tapes and `QA/` logs pass through the
   redaction in [`capture.js`](./shared/tapes/capture/capture.js) and
   [`build_rome36.py`](./docs/portal/build_rome36.py) (API keys, JWTs, bearer
   tokens, private keys, e-mail addresses). Mask a MaaS key as `sk-oai-****`.
5. **TLS stays on.** Trust a self-signed cluster through its CA file
   (`LLM_CA_BUNDLE`, `MAAS_CA`), not by turning verification off. The two
   in-cluster exceptions say why in place (KServe's auto-rotated serving
   cert in `praxis.yaml`; 302's `run.yaml`).
6. **Least privilege.** Grant a namespace role, not `cluster-admin`; when a
   step needs more, the manual says so and removes it afterwards (102).

## Before every commit

```
shared/scan-secrets.sh
```

It checks the files git would commit for forbidden paths, credentials and
personal e-mail addresses, and exits non-zero on any finding. The same scan
runs on every push and pull request in the
[evidence gate](./.github/workflows/evidence-gate.yml), and `.gitignore`
blocks the common credential files as a second line.
