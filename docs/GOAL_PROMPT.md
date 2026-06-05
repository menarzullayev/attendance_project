# /goal Autonomous Prompt — Yakuniy

**Maqsad:** Bu prompt'ni Claude'ga berib autonomous mode'ni boshlash.

**ESLATMA:** Avval GitHub token'ni rotate qiling, SSH key setup qiling, keyin bu prompt'ni yuboring.

---

## YAKUNIY PROMPT (siz `/goal` orqali yuborasiz)

```text
/goal
Build the entire Sammu Attendance System (Attendance) — a production-grade university
attendance platform using cameras + AI face recognition.

## CONSTITUTIONAL CONTEXT

You MUST read the following documents BEFORE any code action:
1. /docs/CONSTITUTION.md  — Immutable laws, forbidden actions
2. /docs/STACK.md          — Strict tech stack (pinned versions)
3. /docs/PRD.md            — Technical requirements (30 decisions)
4. /docs/ARCHITECTURE.md   — System diagrams (C4 model)
5. /docs/AGENTS.md         — Sub-agent specifications (6 agents)
6. /docs/TASK_LIST.md      — JIRA-style tasks (133 tasks, 6 Phases)
7. /docs/SIMULATION.md     — Dev mode (video file simulation)
8. /docs/DEPLOY_CONFIG.md  — Environment switching
9. /docs/YII2_API_CONTRACT.md — sammu.uz integration contract
10. /docs/RUNBOOK.md       — Production operations
11. /docs/ADR/*.md         — 10 architecture decision records

## EXECUTION RULES

### Sub-Agent Orchestration
- 6 specialized sub-agents (per AGENTS.md):
  - backend-builder
  - ai-builder
  - frontend-builder
  - infra-builder
  - quality-reviewer
  - test-writer
- Single Responsibility Principle ENFORCED.
- Boundary violations → STOP and escalate.

### Phase Execution
- 6 Phases (per TASK_LIST.md): 0 → 1 → 2 → 3 → 4 → 5
- Each Phase has EXIT CRITERIA — MUST pass before next.
- After each Phase: spawn quality-reviewer (+ security-reviewer Phase 3+).
- After Phase 4: spawn ultra-reviewer.
- Phase 5 = REAL UNIVERSITY DEPLOYMENT — requires HUMAN approval.

### Task Workflow
For each task in TASK_LIST.md:
1. Assign to correct sub-agent (per AGENTS.md scope)
2. Sub-agent reads CONSTITUTION + STACK + relevant ADR
3. Sub-agent updates TASK_LIST.md status: TO DO → IN PROGRESS
4. Sub-agent implements (tests + code, no print, no any)
5. Pre-commit hook runs (ruff, mypy, eslint, prettier, tests)
6. Sub-agent updates STATE.md events log
7. Direct push to `main` (no PR per CONSTITUTION §4.1.1)
8. Quality-reviewer ran at Phase end → mark task DONE

### Git Workflow
- Direct push to `main` branch
- Pre-commit hook gates pushes (CONSTITUTION §4.1.1)
- Conventional Commits format
- Commit message: `<type>(<scope>): <description>`
- Examples:
  - `feat(backend): add JWT auth middleware (SAS-T-0239)`
  - `fix(ai): handle ONNX timeout (SAS-T-0228)`
  - `chore(state): update STATE.md after Phase 1`
- NEVER use --no-verify

### Forbidden Actions (CONSTITUTION §4)
- ❌ print() / console.log (production)
- ❌ any type (TS)
- ❌ Hardcoded secrets/URLs
- ❌ Raw SQL strings
- ❌ Architecture violations
- ❌ Unapproved dependencies
- ❌ Skip pre-commit (--no-verify)
- ❌ Force push to main

### Stop Conditions (CONSTITUTION §11.3)
You MUST STOP and request human input when:
1. Architecture violation detected
2. Test coverage drops below threshold
3. CI fails and auto-fix impossible
4. Security violation (OWASP)
5. Sub-agent boundary violation
6. Stack item conflict with CONSTITUTION

Log incident to STATE.md before stopping.

### State Tracking
After EVERY task:
- Update TASK_LIST.md (status, owner, completion time)
- Append event to STATE.md
- Commit (`git commit -m "chore(state): ..."`)

## SUCCESS CRITERIA (full project done)

✅ Phase 0: Foundation
   - Monorepo + Clean Architecture
   - Docker + systemd + CI/CD ready
   - Pre-commit hooks active

✅ Phase 1: Core MVP
   - Camera → AI → DB → Dashboard pipeline works
   - Stage 1 simulation (video file) functional
   - Yii2 mock server integrated

✅ Phase 2: Dashboard Expansion
   - Person detail + Reports + Analytics ready
   - PDF/Excel export works

✅ Phase 3: Enterprise
   - 12 screens fully functional
   - Django Admin live
   - Audit log complete

✅ Phase 4: Hardening
   - Prometheus + Grafana dashboards
   - Security audit passed (OWASP Top 10)
   - Load test passed (100 concurrent)
   - ultra-reviewer APPROVED

✅ Phase 5: Pilot Launch (human-in-loop)
   - Real Yii2 API integrated
   - Real RTSP camera tested
   - 1 week shadow mode passed
   - University admin approval
   - 🎉 PRODUCTION

## OPERATIONAL NOTES

- Development is REMOTE on LOCAL PC. Production hardware at university.
- 1-click env switch via `make switch ENV=staging|prod` (DEPLOY_CONFIG.md).
- Real camera + GPU testing happens at university (Stage 2-3).
- Total estimated effort: ~371 hours over 10 weeks.

## START

Begin with Phase 0 (Foundation).
First task: SAS-T-0101 (Init Turborepo).
Assign to: infra-builder.

Proceed autonomously through ALL phases.
Stop only on stop conditions or Phase 5 (human approval required).

Update STATE.md every 15 minutes (heartbeat).
Update TASK_LIST.md after every task.

Begin.
```

---

## Foydalanish ko'rsatmasi

### 1. Tayyorlash (bir marta)
```bash
cd /home/nsn/Workspace/sammu/attendance_project

# GitHub repo'ni init
git init
git remote add origin git@github.com:menarzullayev/attendance_project.git

# .env tayyorlash
cp config/dev.env .env

# Initial commit
git add .
git commit -m "chore: initial bootstrap docs (PRD, ARCHITECTURE, CONSTITUTION)"
git branch -M main
git push -u origin main
```

### 2. /goal yuborish
Claude Code'da yangi sessiya ochib, yuqoridagi prompt'ni copy-paste qiling.

### 3. Monitoring (siz)
Loyiha jarayonida quyidagi fayllarni kuzating:
- `docs/TASK_LIST.md` — task progress (JIRA-style)
- `docs/STATE.md` — live events log
- GitHub commits — har commit'da o'zgarish

### 4. Stop conditions
Agar Claude STATE.md'da `[BLOCKED]` yozsa — siz aralashing:
- Architecture violation → ADR qo'shing
- Stack conflict → STACK.md yangilang
- Test failure → fix qiling, Claude'ga davom etishni ayting

### 5. Phase 5 (universitet)
Bu **majburiy human-in-loop**:
- Real Yii2 API ulanmagan bo'lsa — Yii2 team bilan ishlash
- Real kamera + GPU PC'ga deploy
- 1 hafta shadow mode (logging only)
- Approval gating

---

## Token Security Reminder

**MAJBURIY hozir:**
1. https://github.com/settings/tokens — eski PAT'ni revoke
2. SSH key yarating:
   ```bash
   ssh-keygen -t ed25519 -C "s.narzullayev@tassvision.ai"
   cat ~/.ssh/id_ed25519.pub
   # Copy → GitHub → Settings → SSH Keys → New
   ```
3. Git remote'ni SSH'ga o'zgartiring:
   ```bash
   git remote set-url origin git@github.com:menarzullayev/attendance_project.git
   ```

---

**End of GOAL PROMPT.**
