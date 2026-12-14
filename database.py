# Project:     Vocabulary Quest
# Author:      Thet Tun
# Description: saves all information related to vocabulary sessions, words, and quiz results.

import sqlite3
from datetime import datetime

DB_PATH = "vocab.db"  # created automatically in the folder you run the app from


def init_db(path=DB_PATH):
    """Open the database and return the connection."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS sessions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            language   TEXT NOT NULL,
            topic      TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS words (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id          INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            word                TEXT NOT NULL,
            translation         TEXT NOT NULL,
            example             TEXT NOT NULL,
            example_translation TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS quiz_results (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
            score      INTEGER NOT NULL,
            total      INTEGER NOT NULL,
            taken_at   TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def now():
    """Return the current date and time"""
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def save_session(conn, language, topic, words):
    """Save a language session and return the new session id."""
    cur = conn.execute(
        "INSERT INTO sessions (language, topic, created_at) VALUES (?, ?, ?)",
        (language, topic, now()),
    )
    session_id = cur.lastrowid
    conn.executemany(
        "INSERT INTO words (session_id, word, translation, example, example_translation) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            (session_id, w["word"], w["translation"], w["example"], w["example_translation"])
            for w in words
        ],
    )
    conn.commit()
    return session_id


def save_score(conn, session_id, score, total):
    """Save a quiz score (e.g. 7 out of 10) for the given session."""
    conn.execute(
        "INSERT INTO quiz_results (session_id, score, total, taken_at) VALUES (?, ?, ?, ?)",
        (session_id, score, total, now()),
    )
    conn.commit()


def list_sessions(conn):
    """Return all saved sessions, newest first.

    Each row is (id, language, topic, created_at, number_of_quizzes, best_score_fraction).
    best_score_fraction is None if no quiz has been taken yet.
    """
    return conn.execute(
        """
        SELECT s.id, s.language, s.topic, s.created_at,
               COUNT(q.id), MAX(q.score * 1.0 / q.total)
        FROM sessions s LEFT JOIN quiz_results q ON q.session_id = s.id
        GROUP BY s.id ORDER BY s.id DESC
        """
    ).fetchall()


def get_session(conn, session_id):
    """Return (id, language, topic, created_at) for one session, or None if it does not exist."""
    return conn.execute(
        "SELECT id, language, topic, created_at FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()


def get_words(conn, session_id):
    """Return the saved words of a session as a list of dictionaries."""
    rows = conn.execute(
        "SELECT word, translation, example, example_translation FROM words "
        "WHERE session_id = ? ORDER BY id",
        (session_id,),
    ).fetchall()
    keys = ("word", "translation", "example", "example_translation")
    return [dict(zip(keys, r)) for r in rows]


def get_results(conn, session_id):
    """Return every quiz result of a session as a list of (score, total, taken_at) tuples."""
    return conn.execute(
        "SELECT score, total, taken_at FROM quiz_results WHERE session_id = ? ORDER BY id",
        (session_id,),
    ).fetchall()