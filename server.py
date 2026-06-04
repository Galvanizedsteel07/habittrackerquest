# -*- coding: utf-8 -*-
"""
HabitQuest Python + MySQL Backend Service.
Provides all API logic for user progression, habits, logs, and achievements.
"""

import os
import sys
import json
import mysql.connector
from mysql.connector import Error, errorcode
import hashlib
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timedelta

# MySQL Configuration
DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', 'password'),
    'database': os.getenv('DB_NAME', 'habitquest'),
    'raise_on_warnings': False
}

def get_db_connection():
    """Create and return a MySQL database connection for the configured database."""
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        return conn
    except Error as err:
        if err.errno == errorcode.ER_ACCESS_DENIED_ERROR:
            print("[ERROR] Something is wrong with your user name or password")
        elif err.errno == errorcode.ER_BAD_DB_ERROR:
            print("[WARN] Database does not exist yet")
        else:
            print(f"[ERROR] Database connection failed: {err}")
        return None

def get_admin_connection():
    """Create a MySQL connection without selecting a specific database."""
    admin_config = DB_CONFIG.copy()
    admin_config.pop('database', None)
    try:
        conn = mysql.connector.connect(**admin_config)
        return conn
    except Error as err:
        if err.errno == errorcode.ER_ACCESS_DENIED_ERROR:
            print("[ERROR] Something is wrong with your user name or password")
        else:
            print(f"[ERROR] Admin database connection failed: {err}")
        return None

def init_db():
    print(f"Initializing MySQL database at: {DB_CONFIG['host']}/{DB_CONFIG['database']}")
    admin_conn = get_admin_connection()
    if not admin_conn:
        print("[FATAL] Could not connect to MySQL server")
        sys.exit(1)
    cursor = admin_conn.cursor()
    try:
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_CONFIG['database']} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    except Error as err:
        print(f"[ERROR] Failed to create database: {err}")
        cursor.close()
        admin_conn.close()
        sys.exit(1)
    cursor.close()
    admin_conn.close()

    conn = get_db_connection()
    if not conn:
        print("[FATAL] Could not connect to MySQL database")
        sys.exit(1)
    cursor = conn.cursor()
    
    # Create database if it doesn't exist
    try:
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_CONFIG['database']} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        cursor.execute(f"USE {DB_CONFIG['database']}")
    except Error as err:
        print(f"[ERROR] Failed to create/select database: {err}")
    
    # 1. Users Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        username VARCHAR(255) UNIQUE NOT NULL,
        password_hash VARCHAR(255) NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)
    
    # 2. Profiles Table (with extended RPG fields)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS profiles (
        user_id INT PRIMARY KEY,
        name VARCHAR(255) DEFAULT 'Hero',
        bio TEXT DEFAULT 'Ready to conquer habits!',
        xp INT DEFAULT 0,
        best_streak INT DEFAULT 0,
        total_done INT DEFAULT 0,
        current_streak INT DEFAULT 0,
        avatar_src VARCHAR(255),
        timer_sessions INT DEFAULT 0,
        unlocked_badges JSON DEFAULT '[]',
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)
    
    # 3. Habits Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS habits (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        name VARCHAR(255) NOT NULL,
        category VARCHAR(255) DEFAULT 'Health',
        xp INT DEFAULT 10,
        done INT DEFAULT 0,
        streak_counter INT DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        INDEX idx_user_id (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)
    
    # 4. Streak Log Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS streak_log (
        user_id INT NOT NULL,
        date DATE NOT NULL,
        count INT DEFAULT 1,
        PRIMARY KEY (user_id, date),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)
    
    # 5. Habit Completions (History) Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS habit_completions (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        habit_id INT NOT NULL,
        habit_name VARCHAR(255) NOT NULL,
        category VARCHAR(255) NOT NULL,
        date DATE NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        INDEX idx_user_id (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)
    
    # 6. Timer Sessions Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS timer_sessions (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        duration INT NOT NULL,
        xp_earned INT DEFAULT 0,
        completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        INDEX idx_user_id (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)

    conn.commit()
    cursor.close()
    conn.close()
    print("[OK] MySQL database schema successfully initialized!")


def hash_password(password):
    return hashlib.sha256(password.encode('utf-8')).hexdigest()

class HabitQuestRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Override to prevent clogging Node's spawned server output
        sys.stderr.write("%s - - [%s] %s\n" %
                         (self.address_string(),
                          self.log_date_time_string(),
                          format%args))

    def get_session_id(self):
        # 1. Custom Session Header Support (Preferred)
        x_sess = self.headers.get('X-Session-ID') or self.headers.get('x-session-id')
        if x_sess:
            try:
                return int(str(x_sess).strip())
            except ValueError:
                pass

        # 2. Custom Authorization header Support
        auth_header = self.headers.get('Authorization', '')
        if auth_header:
            if auth_header.startswith('Bearer '):
                try:
                    return int(auth_header.split('Bearer ', 1)[1].strip())
                except ValueError:
                    pass
            else:
                try:
                    return int(auth_header.strip())
                except ValueError:
                    pass

        # 3. Traditional Cookie Fallback
        cookie_header = self.headers.get('Cookie', '')
        if cookie_header:
            for cookie in cookie_header.split(';'):
                cookie = cookie.strip()
                if '=' in cookie:
                    k, v = cookie.split('=', 1)
                    if k == 'session_id':
                        try:
                            return int(v)
                        except ValueError:
                            pass
        return None

    def send_json(self, data, status=200, set_cookie=None, clear_cookie=False):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        # CORS & Credentials
        origin = self.headers.get('Origin')
        if origin:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Access-Control-Allow-Credentials', 'true')
        else:
            self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Cookie, Authorization, X-Session-ID, x-session-id')
        
        if set_cookie:
            self.send_header('Set-Cookie', f'session_id={set_cookie}; Path=/; HttpOnly; SameSite=None; Secure; Max-Age=31536000; Partitioned')
        elif clear_cookie:
            self.send_header('Set-Cookie', 'session_id=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT; HttpOnly; SameSite=None; Secure; Partitioned')
            
        self.end_headers()
        self.wfile.write(json.dumps(data).encode('utf-8'))

    def do_OPTIONS(self):
        self.send_response(204)
        origin = self.headers.get('Origin')
        if origin:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Access-Control-Allow-Credentials', 'true')
        else:
            self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Cookie, Authorization, X-Session-ID, x-session-id')
        self.end_headers()

    def do_GET(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        userId = self.get_session_id()

        if path == '/api/health':
            self.send_json({"status": "ok", "engine": "python-mysql", "timestamp": datetime.now().isoformat()})
            return

        if path == '/api/me':
            if not userId:
                self.send_json({"username": None})
                return
            conn = get_db_connection()
            if not conn:
                self.send_json({"error": "Database connection failed"}, 500)
                return
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT username FROM users WHERE id = %s", (userId,))
            user = cursor.fetchone()
            cursor.close()
            conn.close()
            self.send_json({"username": user['username'] if user else None})
            return

        # Authenticated paths
        if not userId:
            self.send_json({"error": "Player Authentication required"}, 401)
            return

        conn = get_db_connection()
        if not conn:
            self.send_json({"error": "Database connection failed"}, 500)
            return
        cursor = conn.cursor(dictionary=True)

        if path == '/api/profile':
            cursor.execute("SELECT * FROM profiles WHERE user_id = %s", (userId,))
            row = cursor.fetchone()
            if not row:
                # Seed fallback profile
                cursor.execute("SELECT username FROM users WHERE id = %s", (userId,))
                user = cursor.fetchone()
                username = user['username'] if user else 'Hero'
                defaultName = username.capitalize()
                cursor.execute(
                    "INSERT INTO profiles (user_id, name, bio, unlocked_badges) VALUES (%s, %s, %s, %s)",
                    (userId, defaultName, 'Ready to level up!', json.dumps([]))
                )
                conn.commit()
                cursor.execute("SELECT * FROM profiles WHERE user_id = %s", (userId,))
                row = cursor.fetchone()
            
            profile = dict(row)
            # Parse JSON fields
            if isinstance(profile.get('unlocked_badges'), str):
                profile['unlocked_badges'] = json.loads(profile['unlocked_badges'])
            cursor.close()
            conn.close()
            self.send_json(profile)
            return

        elif path == '/api/habits':
            cursor.execute("SELECT * FROM habits WHERE user_id = %s ORDER BY created_at DESC", (userId,))
            rows = cursor.fetchall()
            habits = []
            for r in rows:
                habits.append({
                    "id": r["id"],
                    "name": r["name"],
                    "cat": r["category"],
                    "xp": r["xp"],
                    "done": r["done"] == 1,
                    "streak": r["streak_counter"]
                })
            cursor.close()
            conn.close()
            self.send_json(habits)
            return

        elif path == '/api/streak-log':
            cursor.execute("SELECT date, count FROM streak_log WHERE user_id = %s ORDER BY date DESC", (userId,))
            rows = cursor.fetchall()
            logs = {r["date"].isoformat(): r["count"] for r in rows}
            cursor.close()
            conn.close()
            self.send_json(logs)
            return

        elif path == '/api/completions/history':
            cursor.execute("SELECT * FROM habit_completions WHERE user_id = %s ORDER BY date DESC", (userId,))
            rows = cursor.fetchall()
            history = []
            for r in rows:
                r_dict = dict(r)
                # Convert date to string if needed
                if hasattr(r_dict.get('date'), 'isoformat'):
                    r_dict['date'] = r_dict['date'].isoformat()
                history.append(r_dict)
            cursor.close()
            conn.close()
            self.send_json(history)
            return

        cursor.close()
        conn.close()
        self.send_json({"error": "Not Found"}, 404)

    def do_POST(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        
        # Read req body
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length) if content_length > 0 else b''
        try:
            req_data = json.loads(body.decode('utf-8')) if body else {}
        except Exception:
            req_data = {}

        # Non-authenticated auth actions
        if path == '/api/register':
            username = req_data.get('username', '').strip().lower()
            password = req_data.get('password', '')

            if len(username) < 3:
                self.send_json({"error": "Username must be at least 3 characters."}, 400)
                return
            if not password or len(password) < 6:
                self.send_json({"error": "Password must be at least 6 characters."}, 400)
                return

            conn = get_db_connection()
            if not conn:
                self.send_json({"error": "Database connection failed"}, 500)
                return
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
            existing = cursor.fetchone()
            if existing:
                cursor.close()
                conn.close()
                self.send_json({"error": "Username is already claimed."}, 400)
                return

            pass_hash = hash_password(password)
            cursor.execute("INSERT INTO users (username, password_hash) VALUES (%s, %s)", (username, pass_hash))
            userId = cursor.lastrowid

            # Seed Profile
            cursor.execute(
                "INSERT INTO profiles (user_id, name, bio, unlocked_badges) VALUES (%s, %s, %s, %s)",
                (userId, username.capitalize(), 'Ready to level up!', json.dumps([]))
            )

            # Seed starting classic habits
            default_habits = [
                ('Morning meditation session', 'Mindfulness'),
                ('Read technical writeup', 'Learning'),
                ('Iron health work blocks', 'Fitness')
            ]
            for name, cat in default_habits:
                cursor.execute("INSERT INTO habits (user_id, name, category, xp) VALUES (%s, %s, %s, 10)", (userId, name, cat))

            conn.commit()
            cursor.close()
            conn.close()
            self.send_json({"success": True, "username": username, "session_id": userId}, set_cookie=userId)
            return

        elif path == '/api/login':
            username = req_data.get('username', '').strip().lower()
            password = req_data.get('password', '')

            conn = get_db_connection()
            if not conn:
                self.send_json({"error": "Database connection failed"}, 500)
                return
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
            user = cursor.fetchone()
            cursor.close()
            conn.close()

            if not user or user["password_hash"] != hash_password(password):
                self.send_json({"error": "Invalid user credentials."}, 401)
                return

            self.send_json({"success": True, "username": user["username"], "session_id": user["id"]}, set_cookie=user["id"])
            return

        elif path == '/api/logout':
            self.send_json({"success": True}, clear_cookie=True)
            return

        # Authenticated paths
        userId = self.get_session_id()
        if not userId:
            self.send_json({"error": "Player Authentication required"}, 401)
            return

        conn = get_db_connection()
        if not conn:
            self.send_json({"error": "Database connection failed"}, 500)
            return
        cursor = conn.cursor(dictionary=True)

        if path == '/api/xp/add':
            amount = int(req_data.get('amount', 0))
            cursor.execute("UPDATE profiles SET xp = xp + %s WHERE user_id = %s", (amount, userId))
            conn.commit()
            cursor.close()
            conn.close()
            self.send_json({"success": True})
            return

        elif path == '/api/habits':
            name = req_data.get('name', '').strip()
            category = req_data.get('category', 'Health')
            xp = int(req_data.get('xp', 10))

            if not name:
                cursor.close()
                conn.close()
                self.send_json({"error": "Habit quest name required."}, 400)
                return

            cursor.execute("INSERT INTO habits (user_id, name, category, xp) VALUES (%s, %s, %s, %s)",
                           (userId, name, category, xp))
            last_id = cursor.lastrowid
            conn.commit()
            cursor.close()
            conn.close()

            self.send_json({
                "id": last_id,
                "name": name,
                "cat": category,
                "xp": xp,
                "done": False,
                "streak": 0
            })
            return

        elif path.startswith('/api/habits/') and path.endswith('/complete'):
            # Grab habit ID
            parts = path.split('/')
            try:
                habitId = int(parts[3])
            except ValueError:
                cursor.close()
                conn.close()
                self.send_json({"error": "Invalid Habit ID"}, 400)
                return

            cursor.execute("SELECT * FROM habits WHERE id = %s AND user_id = %s", (habitId, userId))
            habit = cursor.fetchone()
            if not habit:
                cursor.close()
                conn.close()
                self.send_json({"error": "Habit quest not found."}, 404)
                return

            if habit["done"] == 1:
                cursor.close()
                conn.close()
                self.send_json({"error": "Quest already dispatched for today!"}, 400)
                return

            # Seal habit complete
            cursor.execute("UPDATE habits SET done = 1, streak_counter = streak_counter + 1 WHERE id = %s", (habitId,))

            # Add completion record
            today = datetime.now().strftime('%Y-%m-%d')
            cursor.execute(
                "INSERT INTO habit_completions (user_id, habit_id, habit_name, category, date) VALUES (%s, %s, %s, %s, %s)",
                (userId, habitId, habit["name"], habit["category"], today)
            )

            # Record in streak count - MySQL upsert syntax
            cursor.execute("""
                INSERT INTO streak_log (user_id, date, count)
                VALUES (%s, %s, 1)
                ON DUPLICATE KEY UPDATE count = count + 1
            """, (userId, today))

            # Calculate actual streaks
            cursor.execute("SELECT date FROM streak_log WHERE user_id = %s ORDER BY date DESC", (userId,))
            logs = cursor.fetchall()
            log_dates = [l["date"].isoformat() if hasattr(l["date"], 'isoformat') else str(l["date"]) for l in logs]

            current_streak = 0
            yesterday_str = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')

            if today in log_dates or yesterday_str in log_dates:
                check_date = datetime.now() if today in log_dates else (datetime.now() - timedelta(days=1))
                while True:
                    check_str = check_date.strftime('%Y-%m-%d')
                    if check_str in log_dates:
                        current_streak += 1
                        check_date -= timedelta(days=1)
                    else:
                        break

            # Update Profile xp, counters, and streaking metrics
            cursor.execute("""
                UPDATE profiles
                SET xp = xp + %s,
                    total_done = total_done + 1,
                    current_streak = %s,
                    best_streak = GREATEST(best_streak, %s)
                WHERE user_id = %s
            """, (habit["xp"], current_streak, current_streak, userId))

            conn.commit()
            cursor.close()
            conn.close()
            self.send_json({"success": True, "xp_gained": habit["xp"]})
            return

        elif path == '/api/timer/complete':
            duration_minutes = int(req_data.get('duration_minutes', 25))
            duration_seconds = duration_minutes * 60
            xp_earned = int(req_data.get('xp_earned', 50))

            cursor.execute("INSERT INTO timer_sessions (user_id, duration, xp_earned) VALUES (%s, %s, %s)",
                           (userId, duration_seconds, xp_earned))
            
            cursor.execute("""
                UPDATE profiles
                SET timer_sessions = timer_sessions + 1,
                    xp = xp + %s
                WHERE user_id = %s
            """, (xp_earned, userId))

            conn.commit()
            cursor.close()
            conn.close()
            self.send_json({"success": True})
            return

        elif path == '/api/badges/check':
            cursor.execute("SELECT xp, timer_sessions, unlocked_badges FROM profiles WHERE user_id = %s", (userId,))
            profile = cursor.fetchone()
            if not profile:
                cursor.close()
                conn.close()
                self.send_json({"error": "Profile missing."}, 404)
                return

            try:
                if isinstance(profile["unlocked_badges"], str):
                    unlocked = json.loads(profile["unlocked_badges"] or '[]')
                else:
                    unlocked = profile["unlocked_badges"] or []
            except Exception:
                unlocked = []

            # Completions counts by category
            cursor.execute("SELECT category FROM habit_completions WHERE user_id = %s", (userId,))
            completions = cursor.fetchall()
            cats = [c["category"] for c in completions]

            # Best streak
            cursor.execute("SELECT best_streak FROM profiles WHERE user_id = %s", (userId,))
            best_streak_row = cursor.fetchone()
            best_streak = best_streak_row["best_streak"] if best_streak_row else 0

            new_badges = []
            badge_requirements = [
                {'id': 'b1', 'name': 'Seedling', 'icon': '🌱', 'check': lambda: profile["xp"] >= 10},
                {'id': 'b2', 'name': 'On Fire', 'icon': '🔥', 'check': lambda: profile["xp"] >= 50},
                {'id': 'b3', 'name': 'Energized', 'icon': '⚡', 'check': lambda: profile["xp"] >= 100},
                {'id': 'b4', 'name': 'Diamond Champion', 'icon': '💎', 'check': lambda: profile["xp"] >= 300},
                {'id': 'b5', 'name': 'Warlord Champion', 'icon': '🏆', 'check': lambda: profile["xp"] >= 500},
                {'id': 'b6', 'name': 'Habit Legend', 'icon': '🌟', 'check': lambda: profile["xp"] >= 1000},
                {'id': 'b7', 'name': 'Deep Focus Initiative', 'icon': '🎯', 'check': lambda: profile["timer_sessions"] >= 1},
                {'id': 'b8', 'name': 'Timer Monarch', 'icon': '⏳', 'check': lambda: profile["timer_sessions"] >= 5},
                {'id': 'b9', 'name': 'Zen Master', 'icon': '🧘', 'check': lambda: cats.count('Mindfulness') >= 10},
                {'id': 'b10', 'name': 'Iron Wellness', 'icon': '🥗', 'check': lambda: (cats.count('Health') + cats.count('Fitness')) >= 10},
                {'id': 'b11', 'name': 'Scholar Elite', 'icon': '📚', 'check': lambda: cats.count('Learning') >= 10},
                {'id': 'b12', 'name': 'Streak Sovereign', 'icon': '⚡', 'check': lambda: best_streak >= 7}
            ]

            for badge in badge_requirements:
                if badge['id'] not in unlocked and badge['check']():
                    unlocked.append(badge['id'])
                    new_badges.append({'id': badge['id'], 'name': badge['name'], 'icon': badge['icon']})

            if new_badges:
                cursor.execute("UPDATE profiles SET unlocked_badges = %s WHERE user_id = %s", (json.dumps(unlocked), userId))
                conn.commit()

            cursor.close()
            conn.close()
            self.send_json({"new_badges": new_badges, "all_unlocked": unlocked})
            return

        elif path == '/api/reset-database':
            cursor.execute("DELETE FROM habits WHERE user_id = %s", (userId,))
            cursor.execute("DELETE FROM streak_log WHERE user_id = %s", (userId,))
            cursor.execute("DELETE FROM habit_completions WHERE user_id = %s", (userId,))
            cursor.execute("DELETE FROM timer_sessions WHERE user_id = %s", (userId,))
            
            cursor.execute("""
                UPDATE profiles
                SET xp = 0,
                    current_streak = 0,
                    best_streak = 0,
                    total_done = 0,
                    timer_sessions = 0,
                    unlocked_badges = %s
                WHERE user_id = %s
            """, (json.dumps([]), userId))

            # Re-seed basic starting habits
            default_habits = [
                ('Morning meditation session', 'Mindfulness'),
                ('Read technical writeup', 'Learning'),
                ('Iron health work blocks', 'Fitness')
            ]
            for name, cat in default_habits:
                cursor.execute("INSERT INTO habits (user_id, name, category, xp) VALUES (%s, %s, %s, 10)", (userId, name, cat))

            conn.commit()
            cursor.close()
            conn.close()
            self.send_json({"success": True})
            return

        cursor.close()
        conn.close()
        self.send_json({"error": "Not Found"}, 404)

    def do_PUT(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path

        userId = self.get_session_id()
        if not userId:
            self.send_json({"error": "Player Authentication required"}, 401)
            return

        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length) if content_length > 0 else b''
        try:
            req_data = json.loads(body.decode('utf-8')) if body else {}
        except Exception:
            req_data = {}

        conn = get_db_connection()
        if not conn:
            self.send_json({"error": "Database connection failed"}, 500)
            return
        cursor = conn.cursor()

        if path == '/api/profile':
            name = req_data.get('name')
            bio = req_data.get('bio')
            avatar_src = req_data.get('avatar_src')

            cursor.execute("""
                UPDATE profiles 
                SET name = COALESCE(%s, name),
                    bio = COALESCE(%s, bio),
                    avatar_src = COALESCE(%s, avatar_src)
                WHERE user_id = %s
            """, (name, bio, avatar_src, userId))
            conn.commit()
            cursor.close()
            conn.close()
            self.send_json({"success": True})
            return

        cursor.close()
        conn.close()
        self.send_json({"error": "Not Found"}, 404)

    def do_DELETE(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path

        userId = self.get_session_id()
        if not userId:
            self.send_json({"error": "Player Authentication required"}, 401)
            return

        conn = get_db_connection()
        if not conn:
            self.send_json({"error": "Database connection failed"}, 500)
            return
        cursor = conn.cursor()

        if path.startswith('/api/habits/'):
            parts = path.split('/')
            try:
                habitId = int(parts[3])
            except ValueError:
                cursor.close()
                conn.close()
                self.send_json({"error": "Invalid Habit ID"}, 400)
                return

            cursor.execute("DELETE FROM habits WHERE id = %s AND user_id = %s", (habitId, userId))
            conn.commit()
            cursor.close()
            conn.close()
            self.send_json({"success": True})
            return

        cursor.close()
        conn.close()
        self.send_json({"error": "Not Found"}, 404)

def run_server(port=None):
    if port is None:
        port = int(os.environ.get('PYTHON_PORT', 8000))
    init_db()
    server_address = ('0.0.0.0', port)
    httpd = HTTPServer(server_address, HabitQuestRequestHandler)
    print(f"[RUNNING] HabitQuest Python MySQL core running actively on http://0.0.0.0:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Python database API server.")
        sys.exit(0)

if __name__ == '__main__':
    run_server()
