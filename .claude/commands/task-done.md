---
description: Task'ni DONE qilish — status update + STATE log + commit + push
argument-hint: <SAS-T-XXXX> "<commit-message>"
---

# /task-done <task-id> "<commit-msg>"

Argument: $ARGUMENTS

Bu komanda task'ni yakunlash to'liq workflow'ini bajaradi.

## Qadamlar (avtomatik bajariladi)

1. **Validate** task ID format (SAS-T-XXXX)
2. **Run quality checks**:
   - `pre-commit run --all-files` (lint + type + tests)
   - Agar fail bo'lsa — STOP, foydalanuvchiga xato ko'rsat
3. **Update TASK_LIST.md**:
   - Status: `🟡 IN PROGRESS` → `✅ DONE`
   - Completed timestamp qo'shish
4. **Update STATE.md**:
   - Events log'ga `[INFO] Task <id> completed` qo'shish
   - Phase progress yangilash
5. **Git commit**:
   - Conventional Commits format
   - Body'da task ID havola
6. **Git push to main** (pre-commit hook gates)
7. **Report** foydalanuvchiga

## Misol

```
/task-done SAS-T-0101 "init Turborepo workspace"
```

Natija:
```
✅ Task SAS-T-0101 marked DONE
   Commit: chore(infra): init Turborepo workspace (SAS-T-0101)
   Pushed to origin/main
   Phase 0 progress: 1/24 (4%)
```

## Failure recovery

Agar pre-commit fail bo'lsa:
- Task hali ham `🟡 IN PROGRESS`
- STATE.md'ga `[BLOCKED]` event yoziladi
- Foydalanuvchi xato'ni tuzatadi, qaytadan /task-done

## Implementation note

Bu komanda Bash kombinatsiya bilan ishlaydi:
1. `grep -E "SAS-T-XXXX" docs/TASK_LIST.md` — task topish
2. `sed` — status o'zgartirish
3. `git add -p` — barcha o'zgarishlar
4. `git commit -m "..."` — pre-commit hook ishga tushadi
5. `git push origin main` — agar hook clean bo'lsa
