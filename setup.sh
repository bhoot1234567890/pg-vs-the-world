#!/bin/bash
# Stack Cannibalizer — Environment Setup
# =======================================
# Installs and configures all services needed to run the benchmark suite.
# macOS only (Apple Silicon). Run once before first use.

set -e

echo "=== Stack Cannibalizer Setup ==="
echo ""

# ─── PostgreSQL 16 + extensions ───
echo "▸ PostgreSQL 16..."
brew list postgresql@16 &>/dev/null || brew install postgresql@16

# pgvector (compile from source for PG16)
if ! /opt/homebrew/opt/postgresql@16/bin/psql -U postgres -c "SELECT 1 FROM pg_extension WHERE extname='vector'" &>/dev/null; then
    echo "  Compiling pgvector..."
    cd /tmp
    rm -rf pgvector
    git clone --depth 1 https://github.com/pgvector/pgvector.git
    cd pgvector
    export PATH="/opt/homebrew/opt/postgresql@16/bin:$PATH"
    make -j$(sysctl -n hw.ncpu) && make install
fi

# TimescaleDB (compile from source)
if ! /opt/homebrew/opt/postgresql@16/bin/psql -U postgres -c "SELECT 1 FROM pg_extension WHERE extname='timescaledb'" &>/dev/null; then
    echo "  Compiling TimescaleDB..."
    cd /tmp
    rm -rf timescaledb
    git clone --depth 1 https://github.com/timescale/timescaledb.git
    cd timescaledb
    export PATH="/opt/homebrew/opt/postgresql@16/bin:$PATH"
    ./bootstrap && cd build && make -j$(sysctl -n hw.ncpu) && make install
fi

echo "shared_preload_libraries = 'timescaledb,vector'" >> /opt/homebrew/var/postgresql@16/postgresql.conf 2>/dev/null || true
brew services restart postgresql@16

# ─── MongoDB ───
echo "▸ MongoDB..."
brew list mongodb-community &>/dev/null || brew install mongodb/brew/mongodb-community
brew services start mongodb/brew/mongodb-community

# ─── Redis ───
echo "▸ Redis..."
brew list redis &>/dev/null || brew install redis
brew services start redis

# ─── Elasticsearch ───
echo "▸ Elasticsearch 7.17..."
if ! brew list elasticsearch-full &>/dev/null; then
    brew tap elastic/tap
    brew install elastic/tap/elasticsearch-full
fi

# Configure ES to use JDK 17 (bundled JDK is too old for macOS Sequoia)
ES_HOME=/opt/homebrew/Cellar/elasticsearch-full/7.17.4/libexec
JDK17_HOME=/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home
if [ ! -d "$JDK17_HOME" ]; then
    brew install openjdk@17
fi

# Start ES with JDK17, no xpack.ml, no security
ES_JAVA_HOME=$JDK17_HOME $ES_HOME/bin/elasticsearch -d -p /tmp/es.pid \
    -E xpack.ml.enabled=false \
    -E xpack.security.enabled=false

echo "  Elasticsearch starting (wait 20s)..."
sleep 20
curl -s http://localhost:9200/ && echo "  ES ready" || echo "  ES may need manual start"

# ─── Python deps ───
echo "▸ Python packages..."
pip3 install -r requirements.txt

# ─── Node deps (Express API server) ───
echo "▸ Node packages..."
cd "$(dirname "$0")/comparisons/08_api" && npm install

# ─── Create database ───
echo "▸ Creating database..."
/opt/homebrew/opt/postgresql@16/bin/createdb -U postgres stack_compare 2>/dev/null || true
/opt/homebrew/opt/postgresql@16/bin/psql -U postgres -d stack_compare -c "CREATE EXTENSION IF NOT EXISTS pg_trgm; CREATE EXTENSION IF NOT EXISTS pgcrypto;"

# ─── Seed data ───
echo "▸ Seeding 10x data..."
cd "$(dirname "$0")"
python3 setup_seed.py

echo ""
echo "=== Setup complete ==="
echo "Run: KMP_DUPLICATE_LIB_OK=TRUE python3 benchmark.py"
