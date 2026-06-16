# Agent Historical Notes

Use this for non-immediate context that prevents repeated rediscovery.

## Original Adaptive Lighting repository

The original Adaptive Lighting integration, [`basnijholt/adaptive-lighting`](https://github.com/basnijholt/adaptive-lighting), is useful for **implementation approaches**: service interception, reading HA internals, and edge-case entity behavior. Its issues are also useful for product and user research.

Do **not** use it as an architecture reference. This rewrite exists because the original architecture — monolithic coordinator, heavy global state, and poor separation of concerns — was the problem.

When researching how something works in HA, consulting original AL source is acceptable. When deciding how to structure this integration, follow this repository's layered architecture contracts.
