# Security policy

## Deployment guidance

- Keep the default loopback bind for a local instance.
- Do not expose an unauthenticated dashboard or API directly to the public internet.
- For remote access, enable both `PRIME_AUTH_USERNAME` and `PRIME_AUTH_PASSWORD`, terminate TLS at a trusted proxy, restrict network access, and follow the organisation's identity and secret-management policy.
- Do not commit `.env` files, credentials, database files, private keys, or production telemetry.
- Keep the runtime and dependencies updated and review GitHub Actions changes before upgrading pinned action commit SHAs.

## Reporting a vulnerability

Do not publish exploit details in a public issue. Use GitHub's private vulnerability reporting feature when it is enabled for this repository. Otherwise contact the repository maintainer privately through GitHub with a concise description, affected revision, impact, and reproducible steps. Do not include live credentials or sensitive operational data in the report.

## Scope boundary

PRIME is a monitoring and screening reference application. It must not be connected to safety-critical control paths or treated as a protection system. Real deployment requires site-specific threat modelling, access control, network segmentation, logging/monitoring, backup/restore verification, and engineering validation.
