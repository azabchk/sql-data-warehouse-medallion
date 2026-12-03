# ADR 0001: PostgreSQL instead of SQL Server

Status: accepted

## Context
The tutorial this project is inspired by uses SQL Server. I needed a
database I could run anywhere, including CI, with no licensing or
platform constraints, and that matches the stack of the teams I am
applying to (my DATAI internship environment is PostgreSQL-based).

## Decision
PostgreSQL 16, run via Docker Compose locally and as a service container
in GitHub Actions.

## Consequences
- One-command run on any machine with Docker; identical version in CI.
- Stored procedures, `JSONB` quarantine payloads, `md5` row hashing, and
  identity columns are all native.
- SQL dialect differs from the tutorial (e.g. `initcap`, `btrim`,
  `ON CONFLICT`), so every script was written from scratch rather than
  translated line by line — which also keeps the work original.
