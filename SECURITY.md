# Security policy

## Supported versions

There are no numbered releases yet. Security fixes go to the `master` branch, so please keep your
copy up to date. Forks and older commits do not receive separate fixes.

## Reporting a vulnerability

Please report vulnerabilities privately through
[GitHub private vulnerability reporting](https://github.com/Yosef-AlSabbah/Django-eCommerce-API-with-Redis-JWT-Celery-Smart-Search/security/advisories/new).
Do not open a public issue or pull request for a problem that is not fixed yet.

A good report contains:

- the affected endpoint, file or setting, and the commit you looked at
- the steps to reproduce the problem on a local installation
- what someone could do with it
- a suggested fix, if you have one

Please test only on your own installation, with your own data.

## What to expect

The project is maintained by volunteers. These are goals, not guarantees:

| Step | Goal |
| --- | --- |
| First answer | within 5 days |
| Assessment of the report | within 14 days |
| Fix for a serious problem | within 30 days |

You are kept informed in the private report. After the fix is published you are credited below and in
the changelog, unless you prefer not to be.

## Scope

In scope: the code, default settings, Docker files and documentation of this repository.

Out of scope:

- deployments run by other people, and changes made in forks
- development settings (`DEBUG=True`), which are not meant to be reachable by others
- vulnerabilities in dependencies that this project does not use in a vulnerable way; please report
  the vulnerability itself to the dependency
- the services this project connects to, such as Zibal, Postex, SMS.ir and Google
- denial of service by sending very large amounts of traffic

## Acknowledgements

Thank you to the people who reported security problems responsibly:

- **Peter Wilfahrt** ([@p-w](https://github.com/p-w), [pw.is](https://pw.is)): access control of the
  product chat history.
