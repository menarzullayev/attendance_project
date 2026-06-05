---
description: STATE.md ni jonli yangilash — task statuses, events, decisions
argument-hint: [optional message]
---

# /update-state [message]

Argument: $ARGUMENTS

STATE.md'ni hozirgi loyiha holatiga moslash. Bu sub-agentlar kerakli vaqtda chaqirishi kerak.

## Auto-updates

1. **Active agents** — kim hozir ishlayotgani
2. **Completed (recent 20)** — so'nggi tugagan task'lar
3. **In Progress** — hozirgi ishlar
4. **Blocked** — to'siqlar
5. **Decisions Made This Session** — yangi qarorlar
6. **Phase Status** — har Phase progress %
7. **Events Log** — yangi events (last hour)

## When to invoke

- Phase boshlanganda/tugaganda
- Sub-agent task tugatganda
- BLOCKED holat paydo bo'lganda
- Yangi ADR yozilganda
- Har 1 soatda (autonomous mode)
- Manual qachon kerak bo'lsa

## Implementation

```bash
# 1. Parse TASK_LIST.md statuses → counts
TODO=$(grep -c "⬜" docs/TASK_LIST.md)
PROGRESS=$(grep -c "🟡" docs/TASK_LIST.md)
DONE=$(grep -c "✅" docs/TASK_LIST.md)
BLOCKED=$(grep -c "🔴" docs/TASK_LIST.md)

# 2. Per-Phase progress
PHASE_0_DONE=$(awk '/EPIC: Attendance-E-001/,/EPIC: Attendance-E-002/' docs/TASK_LIST.md | grep -c "✅")
PHASE_0_TOTAL=24

# 3. Read recent commits → recent completions
RECENT_COMMITS=$(git log --since="1 hour ago" --pretty=format:"%h %s")

# 4. Write to STATE.md (preserve manual entries)
# Use awk/sed to update specific sections without overwriting whole file
```

## Example

```
/update-state "Phase 0 nearly complete, 22/24 tasks done"
```

Output:
```
✓ STATE.md updated:
  - Active agents: 2 (backend-builder, infra-builder)
  - Completed today: 8 tasks
  - In progress: 2 tasks
  - Phase 0: 22/24 (92%)
  - Events: +5 new entries
```
