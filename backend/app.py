"""
TokenHub - 大模型Token代理平台后端服务
使用Flask构建RESTful API
"""

from flask import Flask, request, jsonify, g
from flask_cors import CORS
from functools import wraps
import sqlite3
import hashlib
import secrets
import time
from datetime import datetime, timedelta
from contextlib import contextmanager

app = Flask(__name__)
CORS(app)

# Database configuration
DATABASE = 'tokenhub.db'
SECRET_KEY = secrets.token_hex(32)

# ============================================
# Database Helpers
# ============================================

@contextmanager
def get_db():
    """Database context manager"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    """Initialize database tables"""
    with get_db() as db:
        # Users table
        db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                name TEXT NOT NULL,
                is_admin INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # API Keys table
        db.execute('''
            CREATE TABLE IF NOT EXISTS api_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                key TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_used_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Balances table
        db.execute('''
            CREATE TABLE IF NOT EXISTS balances (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER UNIQUE NOT NULL,
                free_balance INTEGER DEFAULT 0,
                paid_balance INTEGER DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Transactions table
        db.execute('''
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                amount INTEGER NOT NULL,
                model TEXT,
                input_tokens INTEGER,
                output_tokens INTEGER,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Recharges table
        db.execute('''
            CREATE TABLE IF NOT EXISTS recharges (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tokens INTEGER NOT NULL,
                amount_usd REAL NOT NULL,
                paypal_order_id TEXT,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Withdrawals table
        db.execute('''
            CREATE TABLE IF NOT EXISTS withdrawals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tokens INTEGER NOT NULL,
                amount_usd REAL NOT NULL,
                paypal_email TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Pricing table
        db.execute('''
            CREATE TABLE IF NOT EXISTS pricing (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                model TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                input_price REAL NOT NULL,
                output_price REAL NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Initialize default pricing if not exists
        default_pricing = [
            ('gpt-3.5-turbo', 'GPT-3.5 Turbo', 0.5, 1.5),
            ('gpt-4', 'GPT-4', 3.0, 6.0),
            ('gpt-4-turbo', 'GPT-4 Turbo', 10.0, 30.0),
            ('claude-3-opus', 'Claude-3 Opus', 15.0, 75.0),
            ('claude-3-sonnet', 'Claude-3 Sonnet', 3.0, 15.0),
            ('claude-3-haiku', 'Claude-3 Haiku', 0.25, 1.25),
            ('ernie-4', '文心一言4', 1.2, 3.6),
            ('qwen-2.5', '通义千问2.5', 0.8, 2.4),
            ('deepseek-v3', 'DeepSeek V3', 0.1, 0.3),
            ('deepseek-coder', 'DeepSeek Coder', 0.14, 0.42),
        ]
        
        for model, name, input_price, output_price in default_pricing:
            db.execute('''
                INSERT OR IGNORE INTO pricing (model, name, input_price, output_price)
                VALUES (?, ?, ?, ?)
            ''', (model, name, input_price, output_price))
        
        # Create admin user if not exists
        admin_password = hashlib.sha256('admin123'.encode()).hexdigest()
        db.execute('''
            INSERT OR IGNORE INTO users (email, password_hash, name, is_admin)
            VALUES (?, ?, ?, ?)
        ''', ('admin@tokenhub.dev', admin_password, 'Administrator', 1))
        
        # Give admin initial balance
        db.execute('''
            INSERT OR IGNORE INTO balances (user_id, free_balance, paid_balance)
            SELECT id, 0, 99999999 FROM users WHERE email = 'admin@tokenhub.dev'
        ''')

# ============================================
# Authentication Decorators
# ============================================

def token_required(f):
    """Decorator to require valid API key"""
    @wraps(f)
    def decorated(*args, **kwargs):
        api_key = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not api_key:
            return jsonify({'error': 'API key required'}), 401
        
        with get_db() as db:
            key_row = db.execute(
                'SELECT * FROM api_keys WHERE key = ?', (api_key,)
            ).fetchone()
            
            if not key_row:
                return jsonify({'error': 'Invalid API key'}), 401
            
            # Update last used timestamp
            db.execute(
                'UPDATE api_keys SET last_used_at = CURRENT_TIMESTAMP WHERE id = ?',
                (key_row['id'],)
            )
            
            # Get user info
            user = db.execute(
                'SELECT * FROM users WHERE id = ?', (key_row['user_id'],)
            ).fetchone()
            
            if not user:
                return jsonify({'error': 'User not found'}), 401
            
            g.user = dict(user)
            g.api_key = dict(key_row)
        
        return f(*args, **kwargs)
    return decorated

def jwt_required(f):
    """Decorator to require JWT token (for web auth)"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('X-Auth-Token')
        if not token:
            return jsonify({'error': 'Authentication required'}), 401
        
        with get_db() as db:
            # Simple token validation (in production, use proper JWT)
            user = db.execute(
                'SELECT * FROM users WHERE id = ?', (int(token),)
            ).fetchone()
            
            if not user:
                return jsonify({'error': 'Invalid token'}), 401
            
            g.user = dict(user)
        
        return f(*args, **kwargs)
    return decorated

# ============================================
# Helper Functions
# ============================================

def hash_password(password):
    """Hash password using SHA-256"""
    return hashlib.sha256(password.encode()).hexdigest()

def generate_api_key():
    """Generate a new API key"""
    return 'tk_' + secrets.token_hex(24)

def calculate_cost(model, input_tokens, output_tokens):
    """Calculate cost in tokens for a request"""
    with get_db() as db:
        pricing = db.execute(
            'SELECT * FROM pricing WHERE model = ?', (model,)
        ).fetchone()
        
        if not pricing:
            return None
        
        input_cost = int(input_tokens * pricing['input_price'] / 1000)
        output_cost = int(output_tokens * pricing['output_price'] / 1000)
        
        return input_cost + output_cost

def deduct_balance(user_id, amount):
    """Deduct balance from user account"""
    with get_db() as db:
        balance = db.execute(
            'SELECT * FROM balances WHERE user_id = ?', (user_id,)
        ).fetchone()
        
        if not balance:
            return False
        
        total = balance['free_balance'] + balance['paid_balance']
        if total < amount:
            return False
        
        # Deduct from paid balance first, then free
        if balance['paid_balance'] >= amount:
            db.execute(
                'UPDATE balances SET paid_balance = paid_balance - ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?',
                (amount, user_id)
            )
        else:
            remaining = amount - balance['paid_balance']
            db.execute(
                'UPDATE balances SET paid_balance = 0, free_balance = free_balance - ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?',
                (remaining, user_id)
            )
        
        return True

# ============================================
# Authentication Routes
# ============================================

@app.route('/api/auth/register', methods=['POST'])
def register():
    """Register a new user"""
    data = request.json
    
    if not all(k in data for k in ['email', 'password', 'name']):
        return jsonify({'error': 'Missing required fields'}), 400
    
    password_hash = hash_password(data['password'])
    
    with get_db() as db:
        # Check if email exists
        existing = db.execute(
            'SELECT id FROM users WHERE email = ?', (data['email'],)
        ).fetchone()
        
        if existing:
            return jsonify({'error': 'Email already registered'}), 400
        
        # Create user
        cursor = db.execute(
            'INSERT INTO users (email, password_hash, name) VALUES (?, ?, ?)',
            (data['email'], password_hash, data['name'])
        )
        user_id = cursor.lastrowid
        
        # Give free tokens (100,000)
        db.execute(
            'INSERT INTO balances (user_id, free_balance, paid_balance) VALUES (?, ?, ?)',
            (user_id, 100000, 0)
        )
        
        # Record transaction
        db.execute(
            'INSERT INTO transactions (user_id, type, amount, description) VALUES (?, ?, ?, ?)',
            (user_id, 'bonus', 100000, '注册赠送')
        )
        
        # Generate session token
        token = str(user_id)
        
    return jsonify({
        'message': 'Registration successful',
        'token': token,
        'user': {
            'id': user_id,
            'email': data['email'],
            'name': data['name']
        },
        'bonus': 100000
    }), 201

@app.route('/api/auth/login', methods=['POST'])
def login():
    """Login user"""
    # Support both form-data and JSON
    if request.content_type and 'application/x-www-form-urlencoded' in request.content_type:
        email = request.form.get('username')
        password = request.form.get('password')
    else:
        data = request.json or {}
        email = data.get('email') or data.get('username')
        password = data.get('password')
    
    if not email or not password:
        return jsonify({'error': 'Missing required fields'}), 400
    
    password_hash = hash_password(password)
    
    with get_db() as db:
        user = db.execute(
            'SELECT * FROM users WHERE email = ? AND password_hash = ?',
            (email, password_hash)
        ).fetchone()
        
        if not user:
            return jsonify({'error': 'Invalid credentials'}), 401
        
        token = str(user['id'])
    
    return jsonify({
        'access_token': token,
        'token': token,
        'user': {
            'id': user['id'],
            'email': user['email'],
            'name': user['name'],
            'is_admin': bool(user['is_admin'])
        }
    })

# ============================================
# User Routes
# ============================================

@app.route('/api/user/profile', methods=['GET'])
@jwt_required
def get_profile():
    """Get user profile"""
    with get_db() as db:
        balance = db.execute(
            'SELECT * FROM balances WHERE user_id = ?', (g.user['id'],)
        ).fetchone()
        
        return jsonify({
            'user': {
                'id': g.user['id'],
                'email': g.user['email'],
                'name': g.user['name'],
                'is_admin': bool(g.user['is_admin']),
                'created_at': g.user['created_at']
            },
            'balance': {
                'free': balance['free_balance'] if balance else 0,
                'paid': balance['paid_balance'] if balance else 0,
                'total': (balance['free_balance'] + balance['paid_balance']) if balance else 0
            }
        })

@app.route('/api/user/balance', methods=['GET'])
@jwt_required
def get_balance():
    """Get user balance"""
    with get_db() as db:
        balance = db.execute(
            'SELECT * FROM balances WHERE user_id = ?', (g.user['id'],)
        ).fetchone()
        
        if not balance:
            return jsonify({'free': 0, 'paid': 0, 'total': 0})
        
        return jsonify({
            'free': balance['free_balance'],
            'paid': balance['paid_balance'],
            'total': balance['free_balance'] + balance['paid_balance']
        })

# ============================================
# API Key Routes
# ============================================

@app.route('/api/keys', methods=['GET'])
@jwt_required
def list_keys():
    """List user's API keys"""
    with get_db() as db:
        keys = db.execute(
            'SELECT id, name, created_at, last_used_at FROM api_keys WHERE user_id = ?',
            (g.user['id'],)
        ).fetchall()
        
        return jsonify({'keys': [dict(k) for k in keys]})

@app.route('/api/keys', methods=['POST'])
@jwt_required
def create_key():
    """Create new API key"""
    data = request.json
    name = data.get('name', 'API Key')
    
    api_key = generate_api_key()
    
    with get_db() as db:
        cursor = db.execute(
            'INSERT INTO api_keys (user_id, key, name) VALUES (?, ?, ?)',
            (g.user['id'], api_key, name)
        )
        
        return jsonify({
            'id': cursor.lastrowid,
            'key': api_key,
            'name': name,
            'created_at': datetime.now().isoformat()
        }), 201

@app.route('/api/keys/<int:key_id>', methods=['DELETE'])
@jwt_required
def delete_key(key_id):
    """Delete API key"""
    with get_db() as db:
        key = db.execute(
            'SELECT * FROM api_keys WHERE id = ? AND user_id = ?',
            (key_id, g.user['id'])
        ).fetchone()
        
        if not key:
            return jsonify({'error': 'Key not found'}), 404
        
        db.execute('DELETE FROM api_keys WHERE id = ?', (key_id,))
        
        return jsonify({'message': 'Key deleted'})

# ============================================
# Token Proxy Routes (Core Functionality)
# ============================================

@app.route('/v1/chat/completions', methods=['POST'])
@token_required
def chat_completions():
    """Proxy chat completions to upstream API"""
    data = request.json
    
    model = data.get('model', 'gpt-3.5-turbo')
    messages = data.get('messages', [])
    
    # Calculate input tokens (simplified - in production, use proper tokenization)
    input_text = ' '.join([m.get('content', '') for m in messages])
    input_tokens = len(input_text) // 4  # Rough estimate
    
    # Estimate output tokens (can be adjusted based on max_tokens)
    max_tokens = data.get('max_tokens', 1000)
    output_tokens = min(max_tokens, 2000)  # Cap for estimation
    
    # Calculate cost
    cost = calculate_cost(model, input_tokens, output_tokens)
    
    if cost is None:
        return jsonify({'error': f'Model {model} not supported'}), 400
    
    # Check and deduct balance
    if not deduct_balance(g.user['id'], cost):
        return jsonify({
            'error': 'Insufficient balance',
            'required': cost,
            'message': 'Please recharge your account'
        }), 402
    
    # Record transaction
    with get_db() as db:
        db.execute('''
            INSERT INTO transactions (user_id, type, amount, model, input_tokens, output_tokens, description)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (g.user['id'], 'consume', -cost, model, input_tokens, output_tokens, 'API调用'))
    
    # In production, this would forward the request to the actual upstream API
    # For now, return a mock response
    mock_response = {
        'id': f'chatcmpl-{secrets.token_hex(12)}',
        'object': 'chat.completion',
        'created': int(time.time()),
        'model': model,
        'choices': [{
            'index': 0,
            'message': {
                'role': 'assistant',
                'content': 'This is a mock response. In production, this would be the actual API response.'
            },
            'finish_reason': 'stop'
        }],
        'usage': {
            'prompt_tokens': input_tokens,
            'completion_tokens': output_tokens,
            'total_tokens': input_tokens + output_tokens
        }
    }
    
    return jsonify(mock_response)

@app.route('/v1/embeddings', methods=['POST'])
@token_required
def embeddings():
    """Proxy embeddings to upstream API"""
    data = request.json
    
    model = data.get('model', 'text-embedding-ada-002')
    input_text = data.get('input', '')
    
    # Calculate tokens
    input_tokens = len(input_text) // 4
    
    # Fixed cost for embeddings
    cost = max(1, input_tokens // 100)
    
    if not deduct_balance(g.user['id'], cost):
        return jsonify({
            'error': 'Insufficient balance'
        }), 402
    
    with get_db() as db:
        db.execute('''
            INSERT INTO transactions (user_id, type, amount, model, input_tokens, description)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (g.user['id'], 'consume', -cost, model, input_tokens, 'Embeddings'))
    
    mock_response = {
        'object': 'list',
        'data': [{
            'object': 'embedding',
            'embedding': [0.1] * 1536,
            'index': 0
        }],
        'model': model,
        'usage': {
            'prompt_tokens': input_tokens,
            'total_tokens': input_tokens
        }
    }
    
    return jsonify(mock_response)

# ============================================
# Pricing Routes
# ============================================

@app.route('/api/pricing', methods=['GET'])
def get_pricing():
    """Get all model pricing"""
    with get_db() as db:
        pricing = db.execute('SELECT * FROM pricing ORDER BY name').fetchall()
        return jsonify({'pricing': [dict(p) for p in pricing]})

@app.route('/api/pricing/<model>', methods=['GET'])
def get_model_pricing(model):
    """Get pricing for specific model"""
    with get_db() as db:
        pricing = db.execute(
            'SELECT * FROM pricing WHERE model = ?', (model,)
        ).fetchone()
        
        if not pricing:
            return jsonify({'error': 'Model not found'}), 404
        
        return jsonify(dict(pricing))

# ============================================
# Recharge Routes
# ============================================

@app.route('/api/recharge/create', methods=['POST'])
@jwt_required
def create_recharge():
    """Create a recharge order"""
    data = request.json
    
    tokens = data.get('tokens', 0)
    if tokens < 1000:
        return jsonify({'error': 'Minimum recharge is 1000 tokens'}), 400
    
    amount_usd = tokens / 1000000  # $1 per million tokens
    
    with get_db() as db:
        cursor = db.execute('''
            INSERT INTO recharges (user_id, tokens, amount_usd, status)
            VALUES (?, ?, ?, ?)
        ''', (g.user['id'], tokens, amount_usd, 'pending'))
        
        recharge_id = cursor.lastrowid
        
    # In production, this would create a PayPal order
    paypal_order_url = f'https://www.paypal.com/checkoutnow?token={secrets.token_hex(16)}'
    
    return jsonify({
        'recharge_id': recharge_id,
        'tokens': tokens,
        'amount_usd': amount_usd,
        'paypal_url': paypal_order_url
    })

@app.route('/api/recharge/callback', methods=['POST'])
def recharge_callback():
    """PayPal IPN callback (simulated)"""
    data = request.json
    
    recharge_id = data.get('recharge_id')
    paypal_order_id = data.get('paypal_order_id')
    
    with get_db() as db:
        recharge = db.execute(
            'SELECT * FROM recharges WHERE id = ?', (recharge_id,)
        ).fetchone()
        
        if not recharge:
            return jsonify({'error': 'Recharge not found'}), 404
        
        if recharge['status'] != 'pending':
            return jsonify({'error': 'Already processed'}), 400
        
        # Update recharge status
        db.execute('''
            UPDATE recharges SET status = ?, paypal_order_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', ('completed', paypal_order_id, recharge_id))
        
        # Add tokens to user balance
        db.execute('''
            UPDATE balances SET paid_balance = paid_balance + ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
        ''', (recharge['tokens'], recharge['user_id']))
        
        # Record transaction
        db.execute('''
            INSERT INTO transactions (user_id, type, amount, description)
            VALUES (?, ?, ?, ?)
        ''', (recharge['user_id'], 'recharge', recharge['tokens'], f'充值 {recharge["tokens"]} Tokens'))
    
    return jsonify({'message': 'Success'})

@app.route('/api/recharge/history', methods=['GET'])
@jwt_required
def recharge_history():
    """Get recharge history"""
    with get_db() as db:
        recharges = db.execute('''
            SELECT * FROM recharges WHERE user_id = ? ORDER BY created_at DESC
        ''', (g.user['id'],)).fetchall()
        
        return jsonify({'recharges': [dict(r) for r in recharges]})

# ============================================
# Withdrawal Routes
# ============================================

@app.route('/api/withdraw/request', methods=['POST'])
@jwt_required
def request_withdraw():
    """Request a withdrawal"""
    data = request.json
    
    tokens = data.get('tokens', 0)
    paypal_email = data.get('paypal_email', '')
    
    if tokens < 10000:
        return jsonify({'error': 'Minimum withdrawal is 10,000 tokens'}), 400
    
    if not paypal_email:
        return jsonify({'error': 'PayPal email required'}), 400
    
    amount_usd = tokens / 1000000  # $0.01 per 10,000 tokens
    fee = amount_usd * 0.05  # 5% fee
    net_amount = amount_usd - fee
    
    with get_db() as db:
        # Check balance
        balance = db.execute(
            'SELECT paid_balance FROM balances WHERE user_id = ?', (g.user['id'],)
        ).fetchone()
        
        if balance['paid_balance'] < tokens:
            return jsonify({'error': 'Insufficient balance'}), 400
        
        # Deduct from balance
        db.execute('''
            UPDATE balances SET paid_balance = paid_balance - ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
        ''', (tokens, g.user['id']))
        
        # Create withdrawal request
        cursor = db.execute('''
            INSERT INTO withdrawals (user_id, tokens, amount_usd, paypal_email, status)
            VALUES (?, ?, ?, ?, ?)
        ''', (g.user['id'], tokens, net_amount, paypal_email, 'pending'))
        
        # Record transaction
        db.execute('''
            INSERT INTO transactions (user_id, type, amount, description)
            VALUES (?, ?, ?, ?)
        ''', (g.user['id'], 'withdraw', -tokens, f'提现申请 ${amount_usd:.2f}'))
        
        return jsonify({
            'withdraw_id': cursor.lastrowid,
            'tokens': tokens,
            'amount_usd': amount_usd,
            'fee': fee,
            'net_amount': net_amount,
            'status': 'pending'
        }), 201

@app.route('/api/withdraw/history', methods=['GET'])
@jwt_required
def withdraw_history():
    """Get withdrawal history"""
    with get_db() as db:
        withdrawals = db.execute('''
            SELECT * FROM withdrawals WHERE user_id = ? ORDER BY created_at DESC
        ''', (g.user['id'],)).fetchall()
        
        return jsonify({'withdrawals': [dict(w) for w in withdrawals]})

# ============================================
# Transaction History
# ============================================

@app.route('/api/transactions', methods=['GET'])
@jwt_required
def get_transactions():
    """Get transaction history"""
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    transaction_type = request.args.get('type')
    
    with get_db() as db:
        query = 'SELECT * FROM transactions WHERE user_id = ?'
        params = [g.user['id']]
        
        if transaction_type:
            query += ' AND type = ?'
            params.append(transaction_type)
        
        query += ' ORDER BY created_at DESC LIMIT ? OFFSET ?'
        params.extend([per_page, (page - 1) * per_page])
        
        transactions = db.execute(query, params).fetchall()
        
        # Get total count
        count_query = 'SELECT COUNT(*) as total FROM transactions WHERE user_id = ?'
        if transaction_type:
            count_query += ' AND type = ?'
        
        total = db.execute(count_query, params[:2] if transaction_type else [g.user['id']]).fetchone()['total']
        
        return jsonify({
            'transactions': [dict(t) for t in transactions],
            'page': page,
            'per_page': per_page,
            'total': total
        })

# ============================================
# Admin Routes
# ============================================

@app.route('/api/admin/users', methods=['GET'])
@jwt_required
def admin_list_users():
    """List all users (admin only)"""
    if not g.user['is_admin']:
        return jsonify({'error': 'Admin access required'}), 403
    
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 50, type=int)
    
    with get_db() as db:
        users = db.execute('''
            SELECT u.*, b.free_balance, b.paid_balance
            FROM users u
            LEFT JOIN balances b ON u.id = b.user_id
            ORDER BY u.created_at DESC
            LIMIT ? OFFSET ?
        ''', (per_page, (page - 1) * per_page)).fetchall()
        
        return jsonify({'users': [dict(u) for u in users]})

@app.route('/api/admin/balance/<int:user_id>', methods=['PUT'])
@jwt_required
def admin_adjust_balance(user_id):
    """Adjust user balance (admin only)"""
    if not g.user['is_admin']:
        return jsonify({'error': 'Admin access required'}), 403
    
    data = request.json
    free_amount = data.get('free_amount', 0)
    paid_amount = data.get('paid_amount', 0)
    
    with get_db() as db:
        if free_amount > 0:
            db.execute('''
                UPDATE balances SET free_balance = free_balance + ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
            ''', (free_amount, user_id))
        elif free_amount < 0:
            db.execute('''
                UPDATE balances SET free_balance = free_balance - ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND free_balance >= ?
            ''', (-free_amount, user_id, -free_amount))
        
        if paid_amount > 0:
            db.execute('''
                UPDATE balances SET paid_balance = paid_balance + ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
            ''', (paid_amount, user_id))
        elif paid_amount < 0:
            db.execute('''
                UPDATE balances SET paid_balance = paid_balance - ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND paid_balance >= ?
            ''', (-paid_amount, user_id, -paid_amount))
        
        # Record transaction
        if free_amount != 0:
            db.execute('''
                INSERT INTO transactions (user_id, type, amount, description)
                VALUES (?, ?, ?, ?)
            ''', (user_id, 'admin_adjust', free_amount, f'管理员调整'))
        
        if paid_amount != 0:
            db.execute('''
                INSERT INTO transactions (user_id, type, amount, description)
                VALUES (?, ?, ?, ?)
            ''', (user_id, 'admin_adjust', paid_amount, f'管理员调整'))
    
    return jsonify({'message': 'Balance adjusted'})

@app.route('/api/admin/pricing', methods=['PUT'])
@jwt_required
def admin_update_pricing():
    """Update model pricing (admin only)"""
    if not g.user['is_admin']:
        return jsonify({'error': 'Admin access required'}), 403
    
    data = request.json
    model = data.get('model')
    input_price = data.get('input_price')
    output_price = data.get('output_price')
    
    if not all([model, input_price, output_price]):
        return jsonify({'error': 'Missing required fields'}), 400
    
    with get_db() as db:
        db.execute('''
            UPDATE pricing SET input_price = ?, output_price = ?, updated_at = CURRENT_TIMESTAMP
            WHERE model = ?
        ''', (input_price, output_price, model))
    
    return jsonify({'message': 'Pricing updated'})

@app.route('/api/admin/withdrawals/pending', methods=['GET'])
@jwt_required
def admin_pending_withdrawals():
    """Get pending withdrawals (admin only)"""
    if not g.user['is_admin']:
        return jsonify({'error': 'Admin access required'}), 403
    
    with get_db() as db:
        withdrawals = db.execute('''
            SELECT w.*, u.email, u.name
            FROM withdrawals w
            JOIN users u ON w.user_id = u.id
            WHERE w.status = 'pending'
            ORDER BY w.created_at ASC
        ''').fetchall()
        
        return jsonify({'withdrawals': [dict(w) for w in withdrawals]})

@app.route('/api/admin/withdrawals/<int:wid>/approve', methods=['POST'])
@jwt_required
def admin_approve_withdrawal(wid):
    """Approve withdrawal (admin only)"""
    if not g.user['is_admin']:
        return jsonify({'error': 'Admin access required'}), 403
    
    with get_db() as db:
        db.execute('''
            UPDATE withdrawals SET status = 'completed', updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (wid,))
        
        # Update transaction status
        db.execute('''
            UPDATE transactions SET description = description || ' [已处理]'
            WHERE user_id = (SELECT user_id FROM withdrawals WHERE id = ?)
            AND type = 'withdraw'
            AND description LIKE '%提现申请%'
            ORDER BY created_at DESC LIMIT 1
        ''', (wid,))
    
    return jsonify({'message': 'Withdrawal approved'})

@app.route('/api/admin/withdrawals/<int:wid>/reject', methods=['POST'])
@jwt_required
def admin_reject_withdrawal(wid):
    """Reject withdrawal (admin only)"""
    if not g.user['is_admin']:
        return jsonify({'error': 'Admin access required'}), 403
    
    with get_db() as db:
        withdrawal = db.execute('SELECT * FROM withdrawals WHERE id = ?', (wid,)).fetchone()
        
        if not withdrawal:
            return jsonify({'error': 'Withdrawal not found'}), 404
        
        # Refund tokens
        db.execute('''
            UPDATE balances SET paid_balance = paid_balance + ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
        ''', (withdrawal['tokens'], withdrawal['user_id']))
        
        # Update status
        db.execute('''
            UPDATE withdrawals SET status = 'rejected', updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (wid,))
        
        # Record refund transaction
        db.execute('''
            INSERT INTO transactions (user_id, type, amount, description)
            VALUES (?, ?, ?, ?)
        ''', (withdrawal['user_id'], 'refund', withdrawal['tokens'], '提现被拒绝，退款'))
    
    return jsonify({'message': 'Withdrawal rejected and refunded'})

# ============================================
# Health Check
# ============================================

@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'version': '1.0.0'
    })

@app.route('/', methods=['GET'])
def index():
    """Index page"""
    return jsonify({
        'name': 'TokenHub API',
        'version': '1.0.0',
        'docs': '/api/docs'
    })

# ============================================
# Error Handlers
# ============================================

@app.errorhandler(404)
def not_found(e):
    return jsonify({'error': 'Not found'}), 404

@app.errorhandler(500)
def server_error(e):
    return jsonify({'error': 'Internal server error'}), 500

# ============================================
# Main
# ============================================

if __name__ == '__main__':
    init_db()
    print("""
    ╔═══════════════════════════════════════════════╗
    ║                                               ║
    ║   TokenHub API Server                         ║
    ║   大模型Token代理平台                          ║
    ║                                               ║
    ║   Local:   http://localhost:5000              ║
    ║   Admin:   admin@tokenhub.dev / admin123      ║
    ║                                               ║
    ╚═══════════════════════════════════════════════╝
    """)
    app.run(debug=True, host='0.0.0.0', port=5000)
