---
id: QD-DEC-0000
title: Evidence gate for <one budget step>
status: PROPOSED
date: "YYYY-MM-DD"
gate:
  governing_decision: QD-DEC-0002
  step: <owner-set>
  metric: <a metric named in report.schema.json>
  estimator: <how the metric is computed>
  sample_size: <owner-set, sessions>
  threshold: <owner-set>
  direction: <at_least | at_most>
  evaluated_on: "YYYY-MM-DD"
---

## Gate

Fill every field above before any session counted toward the gate is viewed.

## Result

Appended after the evaluation date, with the report ids it reads.
