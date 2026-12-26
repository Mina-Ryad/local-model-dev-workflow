---
name: high-level-design
description: Use when documenting how the components of __APP_NAME__ work together.
---

# High-level design

- Describe responsibilities and agreements between components. Leave private members and algorithms to the low-level design.
- One table for the components: responsibility, what it offers, what it needs, what happens when it fails.
- Follow each main flow from its trigger to what the person sees. Name who starts it and which thread works.
- State qualities as facts that the code shows, such as a size limit, and name the test that checks them.
