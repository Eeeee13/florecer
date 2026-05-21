"""
Seed script — populates Neo4j with a sample Python skill tree.

Run once after the database is up:
    python seed_neo4j.py

Requires NEO4J_* env vars (reads .env automatically).
"""
import asyncio
from neo4j import AsyncGraphDatabase
from core.config import settings

SKILLS = [
    # Python Branch
    {"id": "py-basics",      "name": "Python Basics",         "description": "Variables, types, control flow",        "branch_id": "python", "difficulty": 1},
    {"id": "py-functions",   "name": "Functions & Scope",     "description": "def, args, kwargs, closures",           "branch_id": "python", "difficulty": 2},
    {"id": "py-oop",         "name": "OOP in Python",         "description": "Classes, inheritance, dunder methods",  "branch_id": "python", "difficulty": 3},
    {"id": "py-async",       "name": "Async / Await",         "description": "asyncio, coroutines, event loop",       "branch_id": "python", "difficulty": 4},
    {"id": "py-testing",     "name": "Testing with pytest",   "description": "Unit tests, fixtures, mocking",         "branch_id": "python", "difficulty": 3},
    # Web Branch
    {"id": "web-http",       "name": "HTTP Fundamentals",     "description": "Methods, status codes, headers",        "branch_id": "web",    "difficulty": 1},
    {"id": "web-fastapi",    "name": "FastAPI",                "description": "Routing, Depends, Pydantic",           "branch_id": "web",    "difficulty": 3},
    {"id": "web-auth",       "name": "Auth & JWT",            "description": "OAuth2, JWT, password hashing",         "branch_id": "web",    "difficulty": 4},
    # Data Branch
    {"id": "db-sql",         "name": "SQL Fundamentals",      "description": "SELECT, JOIN, indexes",                 "branch_id": "data",   "difficulty": 2},
    {"id": "db-sqlalchemy",  "name": "SQLAlchemy 2.0",        "description": "ORM, async sessions, migrations",       "branch_id": "data",   "difficulty": 4},
    {"id": "db-neo4j",       "name": "Graph Databases",       "description": "Cypher, nodes, relationships",          "branch_id": "data",   "difficulty": 4},
]

# (prerequisite_id, skill_id)  →  prerequisite REQUIRES skill
EDGES = [
    ("py-basics",    "py-functions"),
    ("py-basics",    "web-http"),
    ("py-basics",    "db-sql"),
    ("py-functions", "py-oop"),
    ("py-functions", "py-testing"),
    ("py-oop",       "py-async"),
    ("py-async",     "web-fastapi"),
    ("web-http",     "web-fastapi"),
    ("web-fastapi",  "web-auth"),
    ("db-sql",       "db-sqlalchemy"),
    ("py-async",     "db-sqlalchemy"),
    ("db-sqlalchemy","db-neo4j"),
]


async def seed():
    driver = AsyncGraphDatabase.driver(
        settings.NEO4J_URI,
        auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
    )
    async with driver.session(database=settings.NEO4J_DATABASE) as session:
        # Clear existing data
        await session.run("MATCH (n) DETACH DELETE n")
        print("Cleared existing graph.")

        # Create skills
        for skill in SKILLS:
            await session.run(
                """
                CREATE (s:Skill {
                    id: $id, name: $name, description: $description,
                    branch_id: $branch_id, difficulty: $difficulty
                })
                """,
                **skill,
            )
        print(f"Created {len(SKILLS)} skill nodes.")

        # Create REQUIRES edges
        for prereq_id, skill_id in EDGES:
            await session.run(
                """
                MATCH (p:Skill {id: $prereq_id}), (s:Skill {id: $skill_id})
                CREATE (p)-[:REQUIRES]->(s)
                """,
                prereq_id=prereq_id,
                skill_id=skill_id,
            )
        print(f"Created {len(EDGES)} REQUIRES relationships.")

    await driver.close()
    print("✅ Neo4j seeded successfully.")


if __name__ == "__main__":
    asyncio.run(seed())
