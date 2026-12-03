# ADR 0004: Quarantine rejected rows, never delete silently

Status: accepted. Rejected rows go to `quarantine.rejected_rows` with
reason + raw payload. Why: row accounting
(`bronze = silver + quarantine`) stays provable, rejects are
inspectable and replayable after a rule fix, and business impact is
measurable (demo: 0.99% revenue protected; real: £431,716.87 of
duplicate value excluded). Cost: storage and one more table to govern.
