---
id: ADR-0009
title: "Property-Based Verification and Mutation Testing Gate"
status: Accepted
domain: "Verification & Quality"
date: '2026-12-18'
---

# ADR-0009: Property-Based Verification and Mutation Testing Gate

## Status
Accepted

## Context
Core identity, cryptography, PKCE, authorization, and sandbox domain modules require stronger invariants than example-based unit tests alone.

## Decision
1. **Property-Based Testing (Hypothesis)**: Domain models, state machines, parsers, and security validators must maintain generative property tests (`@given(...)`).
2. **Mutation Testing (`mutmut >= 80%`)**: Pure domain modules listed in `[tool.mutmut] only_mutate` must achieve at least an 80% effective kill score under `mutmut`.

## Consequences
- Prevents regressions in pure domain logic and enforces high-signal test suites without mutating infrastructure wiring.
