---
tags: [openmw-android]
max_turns: 20
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

My patch calls mallopt(M_PURGE, 0) but the cross-build fails with 'use of undeclared identifier mallopt'. Why, and how do I fix it on Android?
