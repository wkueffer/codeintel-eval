---
name: change-blast-radius
description: Use when reviewing a change, diff or pull request for what it could break, or before modifying a function, record or event that other code depends on.
---

# Change blast radius

A change is unsafe when it adds an assumption that other code does not honor. Find those places by enumeration, not by reading around the diff.

1. Read the diff. Write down each new assumption it makes about code or data it does not itself change. Typical forms: "every caller of F must now also do G", "every record of type T now has field K", "event E is only produced by P".
2. For each assumption, name the shared thing it rests on: a function, a stored record type, a constant, an event.
3. Enumerate every user of that thing. Call `codegraph_callers` for a function and `codegraph_impact` for anything else. Use exact names. Get the full list, not the first few. Leave out tests.
4. Open each user and check it against the assumption. A user that does not honor it is a finding.
5. Rank the findings: users that plainly violate an assumption come first.

Use Grep only for what the graph cannot hold: string keys, config names, text in docs.
