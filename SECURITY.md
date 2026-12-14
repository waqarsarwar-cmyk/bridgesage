# Security

BridgeSage stores project records on the local computer and can run commands that
a person explicitly authorizes. It is not a sandbox, an identity system, or a
vulnerability scanner.

## Known limitations

- Approval records store a reviewer label. BridgeSage does not authenticate that
  person.
- Manual evidence is a declaration. It does not prove the criterion was met.
- Storage assumes one writer. Checks cannot defeat a hostile process that
  changes files at the same time.
- `task verify --allow-commands` runs the configured executable with
  `shell=False`, stdin closed, and a limited environment. The program can
  still read files, use the network, and start other processes. There is no
  sandbox.
- A timeout stops the direct child. Descendant processes can keep running.
- Evidence freshness uses file metadata and, when available, a local Git HEAD.
  It does not prove that every input is unchanged.
- Handoffs and reports omit raw command output, but project text can still be
  sensitive. Review them before sharing.
- JSON records and inputs are limited to 8 MiB. Configuration checks read at
  most 1 MiB. These limits are not a security boundary against a local attacker.
- The command configuration is stored in clear text, including arguments.

## Reporting a vulnerability

No public security email address is designated. Report a vulnerability
privately to Waqar Sarwar, the project maintainer, and do not include live
credentials or private project data in the report.

This repository has not published a release. Do not treat the presence of
`SECURITY.md` as a claim that an independent security audit is complete.
