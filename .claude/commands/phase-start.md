---
description: Yangi Phase'ni boshlash — pre-flight checks + Plan mode + task assignment
argument-hint: <phase-number 0-5>
---

# /phase-start <N>

Argument: $ARGUMENTS

Phase N'ni boshlash. Avval pre-flight checks, keyin task'larni sub-agentlarga taqsimlash.

## Pre-Flight Checks

1. **Previous Phase complete?**
   - Avvalgi Phase'ning `EXIT CRITERIA` bajarilganmi?
   - `quality-reviewer` APPROVED qaytarganmi?
   - Tests passing?

2. **Documentation up-to-date?**
   - CONSTITUTION.md
   - STACK.md
   - Relevant ADRs

3. **Environment ready?**
   - `.env` to'g'ri stage'da
   - Services ishlayotganini tekshirish (PG, Redis)
   - Git clean (no uncommitted)

## Phase Workflow

```
1. Read TASK_LIST.md Phase N section
2. Identify all tasks (SAS-T-NXXX)
3. Group by dependency (parallel-eligible vs serial)
4. Assign to sub-agents per AGENTS.md
5. Spawn parallel sub-agents (when independent)
6. Monitor STATE.md updates
7. At Phase end: invoke quality-reviewer
8. If APPROVED: proceed to Phase N+1
9. If REJECTED: create fix-it tasks, rework
```

## Plan Mode Activation

For Phase N > 0:
- ENTER plan mode automatically (this is non-trivial)
- Generate detailed execution plan
- Present plan for user review
- Begin execution after approval

## Example

```
/phase-start 1
```

Output:
```
🚀 Starting Phase 1 — Core MVP

Pre-flight:
  ✓ Phase 0 EXIT CRITERIA met
  ✓ quality-reviewer APPROVED
  ✓ All Phase 0 tasks DONE
  ✓ Environment: development
  ✓ Services: PG ✓ Redis ✓ Mock Yii2 ✓

Phase 1 tasks: 68 across 10 Stories
Parallel groups identified:
  Group A (backend setup): SAS-T-0201..0210 → backend-builder
  Group B (AI setup): SAS-T-0226..0234 → ai-builder
  Group C (frontend setup): SAS-T-0251..0259 → frontend-builder

Entering plan mode...
[detailed plan presented]

Proceed? (y/n)
```

## Stop conditions

- Previous Phase incomplete → BLOCK, list missing items
- Test coverage below threshold → BLOCK
- Environment not ready → BLOCK with fix steps
