# Security

## Reporting a vulnerability

Please report it privately. On this repository, open the **Security** tab and choose **Report a vulnerability**, which starts a private conversation with the maintainer.

If that button isn't there, open an issue that only says you have a security report and asks for a private way to send it. Don't put any details in the issue.

It helps to include which file or role is affected, the version (a commit hash), the platform you saw it on, what someone could do with it, and the steps to reproduce it. Please leave real host names, addresses, keys and tokens out, even in a private report.

## What to expect

This is a small project with one maintainer and no guaranteed response time. There is no bug bounty. You will be credited for a fix if you want to be.

## Which versions are fixed

Only the latest `main`. Hosts pull it on their next reconcile, so a fix reaches them without a release.

## What counts

Anything in this repository that could let someone gain access to a host or read a secret is worth reporting, including a mistake in how a role configures other software. A flaw in that software itself belongs with its own project, though please say so if Consigliere's defaults make it worse.

What Consigliere trusts, and the limits already known, are described in [docs/security.md](docs/security.md).
