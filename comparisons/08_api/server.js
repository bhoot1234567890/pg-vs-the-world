// Express REST API server for comparison 08
// Traditional approach: Node.js middleware between DB and frontend

const express = require("express");
const { Pool } = require("pg");

const PORT = process.env.PORT || 3099;

const pool = new Pool({
  database: process.env.PGDATABASE || "stack_compare",
  user: process.env.PGUSER || "postgres",
  host: process.env.PGHOST || "/tmp",
});

const app = express();
app.use(express.json());

// Simple token→user_id resolution (normally JWT)
function auth(req, res, next) {
  const header = req.headers.authorization || "";
  const token = header.replace("Bearer ", "");
  // Hardcoded for demo
  if (token === "tok_alice_secret") {
    req.userId = 1;
    next();
  } else if (token === "tok_bob_secret") {
    req.userId = 2;
    next();
  } else {
    res.status(401).json({ error: "Unauthorized" });
  }
}

app.get("/health", (_req, res) => res.json({ ok: true }));

// GET /items → list user's own items
app.get("/items", auth, async (req, res) => {
  try {
    // Row-level security enforces ownership in PG-only approach.
    // Here in Express, we do the filtering manually.
    const result = await pool.query(
      "SELECT id, title, body, created_at FROM api_items WHERE owner_id = $1 ORDER BY id",
      [req.userId]
    );
    res.json(result.rows);
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

// POST /items → create item for user
app.post("/items", auth, async (req, res) => {
  try {
    const { title, body } = req.body;
    const result = await pool.query(
      "INSERT INTO api_items (owner_id, title, body) VALUES ($1, $2, $3) RETURNING id, title, body",
      [req.userId, title, body]
    );
    res.status(201).json(result.rows[0]);
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

app.listen(PORT, () => {
  // Ready — parent process detects via /health
});
