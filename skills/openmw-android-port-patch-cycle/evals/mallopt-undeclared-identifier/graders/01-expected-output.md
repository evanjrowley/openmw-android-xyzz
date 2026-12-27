---
type: llm
focus: trace
weight: 1
---

The result matches this description: Explains the ANDROID_API=21 bionic guard (mallopt is API 26+, M_PURGE is 28+), and that the fix is to resolve the symbol at runtime via dlsym(RTLD_DEFAULT) rather than link it directly.
