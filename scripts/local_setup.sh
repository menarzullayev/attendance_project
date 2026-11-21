#!/usr/bin/env bash
# Local development setup — one-command bootstrap for testing.
#
# Run: bash scripts/local_setup.sh

set -euo pipefail

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

cd "$(dirname "$0")/.."
ROOT="$(pwd)"

echo -e "${GREEN}▶ Sammu Attendance System — Local Setup${NC}"
echo "  Project root: $ROOT"
echo ""

# ─── Step 1: Tool checks ───
echo -e "${GREEN}[1/8]${NC} Checking required tools..."
fail=0
for tool in python3 node pnpm docker ffmpeg; do
    if command -v "$tool" > /dev/null 2>&1; then
        echo "  ✓ $tool"
    else
        echo -e "  ${RED}✗ $tool${NC} — install with: sudo apt install $tool"
        fail=1
    fi
done

if ! command -v uv > /dev/null 2>&1; then
    echo -e "  ${YELLOW}⚠ uv not found — installing...${NC}"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    # Pick up uv on PATH for this script
    export PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"
fi

if [ $fail -eq 1 ]; then
    echo -e "${RED}Missing required tools. Aborting.${NC}"
    exit 1
fi

# ─── Step 2: .env setup ───
echo -e "\n${GREEN}[2/8]${NC} Setting up .env..."
if [ ! -f .env ]; then
    cp config/dev.env .env
    echo "  ✓ Copied config/dev.env → .env"
else
    echo "  ✓ .env already exists (skipping)"
fi

# ─── Step 3: Docker services ───
echo -e "\n${GREEN}[3/8]${NC} Starting Docker services (PostgreSQL + Redis + MinIO)..."
docker compose -f deploy/docker/docker-compose.yml up -d
echo "  Waiting for services to be healthy..."
sleep 5

for i in 1 2 3 4 5 6; do
    if docker compose -f deploy/docker/docker-compose.yml ps | grep -q "healthy"; then
        echo "  ✓ Services healthy"
        break
    fi
    sleep 2
done

# ─── Step 4: Python dependencies ───
echo -e "\n${GREEN}[4/8]${NC} Installing Python dependencies (backend + workers)..."
for app in backend admin worker-ai worker-sync; do
    if [ -d "apps/$app" ]; then
        echo "  Installing apps/$app..."
        (cd "apps/$app" && uv sync 2>&1 | tail -3) || echo -e "  ${YELLOW}⚠ apps/$app install had warnings${NC}"
    fi
done

# ─── Step 5: Node dependencies ───
echo -e "\n${GREEN}[5/8]${NC} Installing Node dependencies..."
pnpm install --no-frozen-lockfile 2>&1 | tail -3

# ─── Step 6: Database migrations ───
echo -e "\n${GREEN}[6/8]${NC} Running database migrations..."
(cd apps/backend && PYTHONPATH=. uv run alembic upgrade head)
echo "  ✓ Migrations applied"

# ─── Step 7: Seed data ───
echo -e "\n${GREEN}[7/8]${NC} Seeding development data..."
PYTHONPATH=apps/backend uv run --project apps/backend python scripts/seed_dev.py 2>&1 | tail -5

# ─── Step 8: Test fixtures ───
echo -e "\n${GREEN}[8/8]${NC} Generating test fixtures (face photos + sample video)..."
if [ -f tests/fixtures/sample_streams/main_gate.mp4 ]; then
    echo "  ✓ Test video already exists (skipping)"
else
    PYTHONPATH=apps/backend uv run --project apps/backend python scripts/generate_test_fixtures.py
fi

# ─── Done ───
echo ""
echo -e "${GREEN}═══════════════════════════════════════════════════════════════${NC}"
echo -e "${GREEN}✓ Local setup complete!${NC}"
echo -e "${GREEN}═══════════════════════════════════════════════════════════════${NC}"
echo ""
echo "Next steps — start services in separate terminals:"
echo ""
echo "  Terminal 1:  make mock-yii2       # Mock Yii2 API (port 9999)"
echo "  Terminal 2:  make backend         # FastAPI (port 8000)"
echo "  Terminal 3:  make ai              # AI worker (Celery)"
echo "  Terminal 4:  make worker-sync     # Sync worker"
echo "  Terminal 5:  make beat            # Celery scheduler"
echo "  Terminal 6:  make frontend        # Next.js (port 3000)"
echo ""
echo "Then open: http://localhost:3000"
echo "Login:     admin@local.dev  /  Test1234!"
echo ""
echo "Verify everything is running:"
echo "  uv run --project apps/backend python scripts/verify_setup.py"
