


import os
from datetime import datetime
from PIL import Image
from flask import Flask, render_template, request, redirect, url_for, flash, abort, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

import cloudinary
import cloudinary.uploader

cloudinary.config(
    cloud_name=os.environ.get('CLOUDINARY_CLOUD_NAME'),
    api_key=os.environ.get('CLOUDINARY_API_KEY'),
    api_secret=os.environ.get('CLOUDINARY_API_SECRET')
)




app = Flask(__name__)
from werkzeug.middleware.proxy_fix import ProxyFix

app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['REMEMBER_COOKIE_SAMESITE'] = 'Lax'

from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect


import re
from markupsafe import Markup, escape

@app.template_filter('linkify')
def linkify_filter(text):
    if not text:
        return ''
    escaped = str(escape(text))
    url_pattern = re.compile(r'((?:https?://|www\.)[^\s<]+)')
    def replace_url(match):
        url = match.group(1)
        href = url if url.startswith(('http://', 'https://')) else 'https://' + url
        return f'<a href="{href}" target="_blank" rel="noopener noreferrer" style="color: #0866ff; text-decoration: underline; word-break: break-all;">{url}</a>'
    return Markup(url_pattern.sub(replace_url, escaped))

# 1. Harden Session Cookies & Limit Upload Size to 8 MB
app.config.update(
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    MAX_CONTENT_LENGTH=8 * 1024 * 1024
)

# 2. Enable Global CSRF Protection
csrf = CSRFProtect(app)

# 3. Enable Rate Limiting (Blocks Brute-Force & Spam Bots)
def _real_client_ip():
    return (
        request.headers.get('CF-Connecting-IP')
        or (request.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
        or request.remote_addr
    )

limiter = Limiter(key_func=_real_client_ip, app=app, default_limits=["300 per minute"])


# 4. Add Browser Security Headers


@app.after_request
def add_security_headers(response):
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        from flask import session
        session.pop('_flashes', None)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    return response

app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-this-to-a-long-random-secret-key')
from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

# Fix Render/Railway postgres:// URL format if needed
db_url = os.environ.get('DATABASE_URL', 'postgresql+psycopg://postgres:yourpassword@localhost:5400/sa_db')
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
elif db_url.startswith("postgresql://") and "+psycopg" not in db_url:
    db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config['SQLALCHEMY_DATABASE_URI'] = db_url

#app.config['SECRET_KEY'] = 'change-this-to-a-long-random-secret-key'
#app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql+psycopg://postgres:yourpassword@localhost:5400/sa_db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024

UPLOAD_FOLDER = os.path.join('static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

db = SQLAlchemy(app)
app.secret_key = os.environ.get('SECRET_KEY') or 'sa-feed-static-prod-secret-2026'
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = ''

import traceback

@app.errorhandler(500)
def handle_500_error(e):
    print("500 ERROR TRACEBACK:\n", traceback.format_exc(), flush=True)
    return "Internal Server Error", 500

@app.errorhandler(413)
def file_too_large(e):
    flash('Video is too large! Please choose a file under 50 MB.')
    return redirect(url_for('feed'))


from authlib.integrations.flask_client import OAuth

oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=os.environ.get('GOOGLE_CLIENT_ID'),
    client_secret=os.environ.get('GOOGLE_CLIENT_SECRET'),
    authorize_url="".join(["https", "://", "accounts.", "google.com", "/o/oauth2/v2/auth"]),
    access_token_url="".join(["https", "://", "oauth2.", "googleapis.com", "/token"]),
    jwks_uri="".join(["https", "://", "www.", "googleapis.com", "/oauth2/v3/certs"]),
    userinfo_endpoint="".join(["https", "://", "openidconnect.", "googleapis.com", "/v1/userinfo"]),
    client_kwargs={'scope': 'openid email profile'}
)




class Post(db.Model):
    __tablename__ = 'posts'
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=True)
    image_filename = db.Column(db.String(256), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category = db.Column(db.String(40), default='General')

    likes = db.relationship('Like', backref='post', cascade='all, delete-orphan', lazy=True)
    comments = db.relationship('Comment', backref='post', cascade='all, delete-orphan', order_by='Comment.created_at', lazy=True)

    def is_liked_by(self, user):
        return any(like.user_id == user.id for like in self.likes)

class Like(db.Model):
    __tablename__ = 'likes'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=False)

class Comment(db.Model):
    __tablename__ = 'comments'
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=False)
    author = db.relationship('User')

class Notification(db.Model):
    __tablename__ = 'notifications'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id'), nullable=True) 
    message = db.Column(db.String(255), nullable=False)
    post_id = db.Column(db.Integer, nullable=True)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
class PushSubscription(db.Model):
    __tablename__ = 'push_subscriptions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    subscription_json = db.Column(db.Text, nullable=False, unique=True)

class DonationSettings(db.Model):
    __tablename__ = 'donation_settings'
    id = db.Column(db.Integer, primary_key=True)
    banner_url = db.Column(db.String(500), nullable=True)
    max_users = db.Column(db.Integer, default=100)
    admin_lat = db.Column(db.Float, default=-13.9626)  # Lilongwe default
    admin_lng = db.Column(db.Float, default=33.7741)
    admin_location_label = db.Column(db.String(150), default="SA Feed HQ — Lilongwe, Malawi")
   
    intl_name = db.Column(db.String(150), default="YOUR FULL NAME OR ORG")
    intl_bank = db.Column(db.String(150), default="National Bank of Malawi / Standard Bank")
    intl_acc = db.Column(db.String(100), default="0000000000000")
    intl_swift = db.Column(db.String(50), default="NBMAMWMW")
    intl_branch = db.Column(db.String(150), default="Blantyre Branch, Malawi")
    local_bank = db.Column(db.String(100), default="0000000000000")
    mpamba = db.Column(db.String(50), default="+265 88X XXX XXX")
    airtel = db.Column(db.String(50), default="+265 99X XXX XXX")
    paypal_link = db.Column(db.String(300), default="")
    crypto_wallet = db.Column(db.String(200), default="")

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    password_hash = db.Column(db.String(256), nullable=True)
    avatar_url = db.Column(db.String(500), nullable=True)
    is_admin = db.Column(db.Boolean, default=False)
    phone_number = db.Column(db.String(30), nullable=True)
    email_verified = db.Column(db.Boolean, default=False)
    passkey_id = db.Column(db.String(255), nullable=True)
    phone = db.Column(db.String(40), nullable=True)
    contact_email = db.Column(db.String(120), nullable=True)
    contact_verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow)
    posts = db.relationship('Post', backref='author', lazy=True)
    facebook_id = db.Column(db.String(80), default='')

       
    


class AuthEvent(db.Model):
    __tablename__ = 'auth_events'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    event_type = db.Column(db.String(20), nullable=False)  # 'signup' or 'login'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Story(db.Model):
    __tablename__ = 'stories'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    media_url = db.Column(db.String(500), nullable=True)
    caption = db.Column(db.String(250), nullable=True)
    bg_color = db.Column(db.String(30), default='#0866ff')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    user = db.relationship('User')

class Review(db.Model):
    __tablename__ = 'reviews'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    rating = db.Column(db.Integer, default=5)
    content = db.Column(db.String(400), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User')

class BroadcastSession(db.Model):
    __tablename__ = 'broadcast_sessions'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), default='SA Feed Live Broadcast')
    stream_mode = db.Column(db.String(30), default='cam')  # 'cam', 'youtube', or 'chat'
    stream_url = db.Column(db.String(500), nullable=True)
    is_live = db.Column(db.Boolean, default=False)
    started_at = db.Column(db.DateTime, default=datetime.utcnow)

class BroadcastMessage(db.Model):
    __tablename__ = 'broadcast_messages'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    text = db.Column(db.String(400), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User')

class BroadcastGuest(db.Model):
    __tablename__ = 'broadcast_guests'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    status = db.Column(db.String(20), default='pending')  # 'pending', 'approved', 'rejected', 'removed'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User')

class CalendarEvent(db.Model):
    __tablename__ = 'calendar_events'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    event_date = db.Column(db.String(10), nullable=False)  # Format: YYYY-MM-DD
    event_time = db.Column(db.String(20), nullable=True)   # Optional e.g. 14:00 CAT
    details = db.Column(db.String(300), nullable=True)
    badge_color = db.Column(db.String(20), default='#0866ff')
    image_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class StudyTopic(db.Model):
    __tablename__ = 'study_topics'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    scripture_ref = db.Column(db.String(80), nullable=True)
    description = db.Column(db.Text, nullable=True)
    is_closed = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)

class StudyMessage(db.Model):
    __tablename__ = 'study_messages'
    id = db.Column(db.Integer, primary_key=True)
    topic_id = db.Column(db.Integer, db.ForeignKey('study_topics.id'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    body = db.Column(db.Text, nullable=True)
    media_url = db.Column(db.String(500), nullable=True)
    media_type = db.Column(db.String(20), nullable=True)  # 'audio', 'doc', 'image', 'video'
    file_name = db.Column(db.String(160), nullable=True)
    reply_to_user = db.Column(db.String(80), nullable=True)
    reply_to_text = db.Column(db.String(160), nullable=True)
    reactions = db.Column(db.String(300), default='{"🙏":0,"❤️":0,"🔥":0,"👍":0,"😂":0,"😮":0}')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref='study_messages')


from sqlalchemy import text

with app.app_context():
    db.create_all()
    
    

    for sql in [
        "ALTER TABLE study_topics ADD COLUMN IF NOT EXISTS description TEXT",
        "ALTER TABLE study_topics ADD COLUMN IF NOT EXISTS is_closed BOOLEAN DEFAULT FALSE",
        "ALTER TABLE study_messages ADD COLUMN IF NOT EXISTS topic_id INTEGER",
        "ALTER TABLE study_messages ADD COLUMN IF NOT EXISTS file_name VARCHAR(160)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone VARCHAR(40)"
    ]:
        try:
            db.session.execute(db.text(sql))
            db.session.commit()
        except Exception:
            db.session.rollback()

    for col_sql in [
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_number VARCHAR(30)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS passkey_id VARCHAR(255)"
    ]:
        try:
            db.session.execute(db.text(col_sql))
            db.session.commit()
        except Exception:
            db.session.rollback()

    try:
        db.session.execute(db.text("ALTER TABLE calendar_events ADD COLUMN IF NOT EXISTS image_url VARCHAR(500)"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(db.text("ALTER TABLE posts ADD COLUMN IF NOT EXISTS category VARCHAR(40) DEFAULT 'General'"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    
    db.session.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;"))
    db.session.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP;"))
    db.session.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_url VARCHAR(500);"))
    db.session.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(120) UNIQUE;"))
    db.session.execute(text("ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL;"))
    db.session.execute(text("ALTER TABLE donation_settings ADD COLUMN IF NOT EXISTS banner_url VARCHAR(500);"))
    db.session.execute(text("ALTER TABLE donation_settings ADD COLUMN IF NOT EXISTS max_users INTEGER DEFAULT 100;"))
    db.session.execute(text("ALTER TABLE notifications ADD COLUMN IF NOT EXISTS post_id INTEGER;"))
    db.session.execute(text("ALTER TABLE donation_settings ADD COLUMN IF NOT EXISTS admin_lat DOUBLE PRECISION DEFAULT -13.9626;"))
    db.session.execute(text("ALTER TABLE donation_settings ADD COLUMN IF NOT EXISTS admin_lng DOUBLE PRECISION DEFAULT 33.7741;"))
    db.session.execute(text("ALTER TABLE donation_settings ADD COLUMN IF NOT EXISTS admin_location_label VARCHAR(150) DEFAULT 'SA Feed HQ — Lilongwe, Malawi';"))

    db.session.commit()

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))
import json
from pywebpush import webpush, WebPushException

from sqlalchemy import text

with app.app_context():
    db.create_all()
    db.session.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_url VARCHAR(500);"))
    db.session.commit()

IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}
VIDEO_EXTENSIONS = {'mp4', 'mov', 'avi', 'mkv', 'webm'}

def allowed_file(filename, allow_video=False):
    if '.' not in filename:
        return False
    ext = filename.rsplit('.', 1)[1].lower()
    if allow_video:
        return ext in (IMAGE_EXTENSIONS | VIDEO_EXTENSIONS)
    return ext in IMAGE_EXTENSIONS

def save_media(file_storage):
    ext = file_storage.filename.rsplit('.', 1)[1].lower()
    if ext in VIDEO_EXTENSIONS:
        upload_result = cloudinary.uploader.upload(
            file_storage,
            resource_type="video",
            folder="news_feed_videos",
            eager=[{"quality": "auto", "fetch_format": "mp4"}]
        )
        return upload_result['secure_url']
    return save_compressed_image(file_storage)

def save_compressed_image(file):
    upload_result = cloudinary.uploader.upload(
        file,
        folder="news_feed_uploads",
        transformation=[{"width": 1080, "crop": "limit", "quality": "auto"}]
    )
    return upload_result['secure_url']
def save_avatar_image(file):
    upload_result = cloudinary.uploader.upload(
        file,
        folder="news_feed_avatars",
        transformation=[{"width": 250, "height": 250, "crop": "fill", "gravity": "face", "quality": "auto"}]
    )
    return upload_result['secure_url']

def get_user_activity_stats(user):
    likes_count = 0
    comments_count = 0
    reviews_count = 0
    live_msgs_count = 0
    posts_count = 0
    days_member = 1

    if user and user.is_authenticated:
        created = getattr(user, 'created_at', None)
        if created:
            days_member = max(1, (datetime.utcnow() - created).days + 1)

        try:
            likes_count = Like.query.filter_by(user_id=user.id).count()
        except Exception:
            pass
        try:
            comments_count = Comment.query.filter_by(user_id=user.id).count()
        except Exception:
            pass
        try:
            reviews_count = Review.query.filter_by(user_id=user.id).count()
        except Exception:
            pass
        try:
            live_msgs_count = BroadcastMessage.query.filter_by(user_id=user.id).count()
        except Exception:
            pass
        try:
            posts_count = Post.query.filter_by(user_id=user.id).count()
        except Exception:
            pass
    else:
        # Fallback to community totals for logged-out guests
        try:
            likes_count = Like.query.count()
            comments_count = Comment.query.count()
            reviews_count = Review.query.count()
            live_msgs_count = BroadcastMessage.query.count()
            posts_count = Post.query.count()
        except Exception:
            pass

    total_actions = likes_count + comments_count + reviews_count + live_msgs_count + posts_count

    if user and user.is_authenticated:
        # Calculate engagement percentage relative to days since registration
        raw_pct = int(round((total_actions / (days_member * 2.5)) * 100))
        usage_pct = min(100, max(15 if total_actions > 0 else 5, raw_pct))
    else:
        usage_pct = 0

    return {
        'is_auth': bool(user and user.is_authenticated),
        'days_member': days_member,
        'usage_pct': usage_pct,
        'likes': likes_count,
        'comments': comments_count,
        'live_chat': live_msgs_count,
        'reviews': reviews_count,
        'posts': posts_count,
        'total': total_actions
    }

@app.route('/upload-avatar', methods=['POST'])
@login_required
def upload_avatar():
    file = request.files.get('avatar')
    if file and file.filename != '' and allowed_file(file.filename):
        current_user.avatar_url = save_avatar_image(file)
        db.session.commit()
        flash('Profile picture updated!')
    return redirect(url_for('feed'))
import re

def is_strong_password(password):
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Z]", password):
        return False, "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return False, "Password must include at least one lowercase letter."
    if not re.search(r"\d", password):
        return False, "Password must include at least one number."
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
        return False, "Password must include at least one special character (e.g. @, #, $, !)."
    return True, ""


@app.route('/login/google')
def login_google():
    active_base = BASE_URL or request.url_root.rstrip('/')
    redirect_uri = f"{active_base}/auth/google/callback"
    return google.authorize_redirect(redirect_uri)


@app.route('/auth/google/callback')
def google_callback():
    try:
        token = google.authorize_access_token()
        user_info = token.get('userinfo') or google.userinfo()
        email = (user_info.get('email') or '').strip().lower()
        name = (user_info.get('name') or email.split('@')[0]).strip()
        picture = user_info.get('picture')

        if not email:
            flash('Google did not provide an email address.')
            return redirect(url_for('login'))

        user = User.query.filter_by(email=email).first()
        if not user:
            if is_user_limit_reached():
                flash('Registration is currently full. Maximum user limit reached.')
                return redirect(url_for('login'))

            base_username = name
            counter = 1
            while User.query.filter_by(username=name).first():
                name = f"{base_username}{counter}"
                counter += 1

            user = User(username=name, email=email, avatar_url=picture)
            db.session.add(user)
            db.session.flush()  # Generates user.id before creating AuthEvent
            db.session.add(AuthEvent(user_id=user.id, event_type='signup'))
            db.session.commit()
            flash('Google account linked and created! Welcome to SA Feed.')
        else:
            if picture and not user.avatar_url:
                user.avatar_url = picture
            db.session.add(AuthEvent(user_id=user.id, event_type='login'))
            db.session.commit()
            flash(f'Account already exists! Welcome back, {user.username}.')

        login_user(user)
        return redirect(url_for('feed'))

    except Exception as e:
        db.session.rollback()
        flash(f'Google login error: {str(e)}')
        return redirect(url_for('login'))

def is_user_limit_reached():
    settings = DonationSettings.query.first()
    limit = settings.max_users if (settings and settings.max_users is not None) else 0
    if limit > 0 and User.query.count() >= limit:
        return True
    return False

@app.route('/register', methods=['GET', 'POST'])
@limiter.limit("20 per hour", methods=["POST"])
def register():
    if request.method == 'POST':
        if is_user_limit_reached():
            flash('Registration is currently full. Maximum user limit reached.')
            return redirect(url_for('login'))

        username = request.form.get('username').strip()
        password = request.form.get('password')
        valid, error_msg = is_strong_password(password)
        if not valid:
            flash(error_msg)
            return redirect(url_for('register'))

        if User.query.filter_by(username=username).first():
            flash('Username already exists.')
            return redirect(url_for('register'))
        first_user = User.query.count() == 0
        new_user = User(username=username, password_hash=generate_password_hash(password), is_admin=first_user)
        db.session.add(new_user)
        db.session.add(AuthEvent(user_id=new_user.id, event_type='signup'))

        db.session.commit()
        login_user(new_user)
        return redirect(url_for('feed'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
@limiter.limit("25 per minute", methods=["POST"])
def login():
    if request.method == 'POST':
        ident = (request.form.get('username') or '').strip()
        password = request.form.get('password') or ''
        user = User.query.filter(
            db.or_(User.username == ident, db.func.lower(User.email) == ident.lower())
        ).first()

        if user and check_password_hash(user.password_hash, password):
            login_user(user, remember=True)
            try:
                db.session.add(AuthEvent(user_id=user.id, event_type='login'))
                db.session.commit()
            except Exception:
                db.session.rollback()
            return redirect(url_for('feed'))

        flash('Invalid username or password.')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))
@app.route('/', methods=['GET', 'POST'])
#@login_required
def feed():
    if request.method == 'POST':
        if not current_user.is_authenticated or not current_user.is_admin:
            abort(403)
        # content = request.form.get('content', '').strip()
        # file = request.files.get('photo')
        # filename = save_compressed_image(file) if (file and file.filename != '' and allowed_file(file.filename)) else None
        # if content or filename:
        #     new_post = Post(content=content, image_filename=filename, author=current_user)
        #     db.session.add(new_post)


        content = request.form.get('content', '').strip()
        file = request.files.get('image')
        image_url = None

        if file and file.filename != '' and allowed_file(file.filename, allow_video=current_user.is_admin):
            image_url = save_media(file)

        category = request.form.get('category', 'General').strip() or 'General'
        if content or image_url:
            new_post = Post(content=content, image_filename=image_url, category=category, user_id=current_user.id)
            db.session.add(new_post)
            db.session.commit()

            if current_user.is_admin:
                push_system_tray_only('New Admin Post', current_user.username, (content or 'Posted a new update')[:80], '/')


        
            members = User.query.filter(User.id != current_user.id).all()
            for m in members:
                #db.session.add(Notification(user_id=m.id, message=f"{current_user.username} shared a new post.", post_id=new_post.id))
                db.session.add(Notification(user_id=m.id, post_id=new_post.id, message=f"{current_user.username} posted an update"))
            db.session.commit()
            # <-- Add this line:
            #send_push_notification([m.id for m in members], "New Post", f"{current_user.username} shared a new post.")
            recipient_ids = [u.id for u in User.query.filter(User.id != current_user.id).all()]
            send_push_notification(recipient_ids, "New Update", content[:80] or "New media posted", url=f"/?post_id={new_post.id}")
        
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'status': 'ok', 'post_id': new_post.id})
        return redirect(url_for('feed'))


    page = request.args.get('page', 1, type=int)

    search_q = request.args.get('q', '').strip()
    selected_cat = request.args.get('cat', 'All').strip() or 'All'

    posts_query = Post.query
    if selected_cat != 'All':
        posts_query = posts_query.filter(Post.category == selected_cat)
    if search_q:
        posts_query = posts_query.filter(Post.content.ilike(f'%{search_q}%'))

    pagination = posts_query.order_by(Post.created_at.desc()).paginate(page=page, per_page=10, error_out=False)


    #pagination = Post.query.order_by(Post.created_at.desc()).paginate(page=page, per_page=10, error_out=False)
    latest_post = Post.query.order_by(Post.id.desc()).first()
    latest_id = latest_post.id if latest_post else 0

    user_notifs = []
    if current_user.is_authenticated:
        user_notifs = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(20).all()

    settings = DonationSettings.query.first()
    if not settings:
        settings = DonationSettings()
        db.session.add(settings)
        db.session.commit()

    #active_stories = Story.query.filter(Story.expires_at > datetime.utcnow()).order_by(Story.created_at.asc()).all()
    active_stories = Story.query.filter(
        Story.expires_at > datetime.utcnow()
    ).order_by(Story.created_at.desc()).all()
    app_reviews = Review.query.order_by(Review.created_at.desc()).limit(20).all()
    broadcast = BroadcastSession.query.first()
    if not broadcast:
        broadcast = BroadcastSession(title='SA Feed Live Broadcast', is_live=False)
        db.session.add(broadcast)
        db.session.commit()
    shared_post_id = request.args.get('post', type=int)
    og_post = Post.query.get(shared_post_id) if shared_post_id else (pagination.items[0] if pagination.items else None)
    calendar_events = CalendarEvent.query.order_by(CalendarEvent.event_date.asc()).all()
    user_activity = get_user_activity_stats(current_user)

    return render_template('index.html', posts=pagination.items, pagination=pagination, notifications=user_notifs, settings=settings, stories=active_stories, 
    reviews=app_reviews, og_post=og_post, events=calendar_events, user_activity=user_activity, broadcast=broadcast, search_q=search_q, latest_id=latest_id,
    selected_cat=selected_cat, gospel_ads=get_ranked_homepage_ads(), vapid_public_key=os.environ.get('VAPID_PUBLIC_KEY', ''))
    

@app.route('/edit/<int:post_id>', methods=['POST'])
@login_required
def edit_post(post_id):
    post = Post.query.get_or_404(post_id)
    if not current_user.is_admin:
        abort(403)
    new_content = request.form.get('content', '').strip()
    if new_content or post.image_filename:
        post.content = new_content
        db.session.commit()
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'status': 'ok', 'post_id': post.id, 'content': post.content})
    return redirect(url_for('feed') + f'#post-{post.id}')

@app.route('/delete/<int:post_id>', methods=['POST', 'GET'])
@app.route('/delete_post/<int:post_id>', methods=['POST', 'GET'])
@app.route('/admin/delete_post/<int:post_id>', methods=['POST', 'GET'])
@login_required
def delete_post(post_id):
    post = Post.query.get_or_404(post_id)
    if not current_user.is_admin and post.user_id != current_user.id:
        abort(403)

    target_id = post.id
    img_name = post.image_filename
    db.session.expunge(post)

    # 1. Remove local uploaded file if present (skips Cloudinary URLs safely)
    if img_name and not img_name.startswith('http'):
        try:
            img_path = os.path.join(app.config['UPLOAD_FOLDER'], img_name)
            if os.path.exists(img_path):
                os.remove(img_path)
        except Exception:
            pass

    # 2. Clear dependent likes and comments before deleting the post row
    for sql in [
        "DELETE FROM likes WHERE post_id = :pid",
        "DELETE FROM comments WHERE post_id = :pid",
        "DELETE FROM posts WHERE id = :pid"
    ]:
        try:
            db.session.execute(db.text(sql), {'pid': target_id})
            db.session.commit()
        except Exception:
            db.session.rollback()

    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'status': 'ok'})
    flash('Post deleted.', 'success')
    return redirect(url_for('feed'))


@app.route('/api/like/<int:post_id>', methods=['POST'])
@login_required
def api_toggle_like(post_id):
    post = Post.query.get_or_404(post_id)
    existing = Like.query.filter_by(user_id=current_user.id, post_id=post.id).first()
    if existing:
        db.session.delete(existing)
        liked = False
    else:
        db.session.add(Like(user_id=current_user.id, post_id=post.id))
        liked = True
        if post.user_id != current_user.id:
            db.session.add(Notification(user_id=post.user_id, message=f"{current_user.username} liked your post.", post_id=post.id))
    db.session.commit()
     # <-- Add these 2 lines:
    if liked and post.user_id != current_user.id:
        send_push_notification([post.user_id], "New Like", f"{current_user.username} liked your post.")
    return jsonify({'liked': liked, 'count': len(post.likes)})

@app.route('/api/comment/<int:post_id>', methods=['POST'])
@login_required
def api_add_comment(post_id):
    post = Post.query.get_or_404(post_id)
    data = request.get_json() or {}
    text = data.get('text', '').strip()
    if not text:
        return jsonify({'error': 'Empty comment'}), 400
    comment = Comment(text=text, user_id=current_user.id, post_id=post.id)
    db.session.add(comment)
    if post.user_id != current_user.id:
        db.session.add(Notification(user_id=post.user_id, message=f"{current_user.username} commented: \"{text[:35]}\"", post_id=post.id))
    db.session.commit()
    # <-- Add these 2 lines:
    if post.user_id != current_user.id:
        send_push_notification([post.user_id], "New Comment", f"{current_user.username} commented: {text[:35]}")
    
    
    return jsonify({
        'id': comment.id,
        'username': current_user.username,
        'initial': current_user.username[0].upper(),
        'avatar_url': current_user.avatar_url or '',
        'is_admin': current_user.is_admin,
        'text': comment.text,
        'count': len(post.comments)
    })

import time
_RECENT_PUSH_CACHE = {}

@app.route('/api/save-subscription', methods=['POST'])
@login_required
def save_subscription():
    sub_data = request.get_json(silent=True) or {}
    endpoint = (sub_data.get('endpoint') or '').strip()
    if not endpoint:
        return jsonify({'error': 'Invalid subscription'}), 400

    # Delete every old row matching this physical device across all logged-in test accounts
    for existing in PushSubscription.query.all():
        try:
            if endpoint in (existing.subscription_json or ''):
                db.session.delete(existing)
        except Exception:
            pass
    db.session.commit()

    db.session.add(PushSubscription(user_id=current_user.id, subscription_json=json.dumps(sub_data)))
    db.session.commit()
    return jsonify({'status': 'ok'})

def send_push_notification(user_ids, title, message, url="/"):
    private_key = os.environ.get('VAPID_PRIVATE_KEY')
    claim_email = os.environ.get('VAPID_CLAIM_EMAIL', 'mailto:admin@newsfeed.com')
    if not private_key or not user_ids:
        return

    # Prevent identical push alerts from sending more than once within 5 seconds
    now = time.time()
    cache_key = (tuple(sorted(set(user_ids))), title, message)
    if now - _RECENT_PUSH_CACHE.get(cache_key, 0) < 5.0:
        return
    _RECENT_PUSH_CACHE[cache_key] = now

    private_key = private_key.replace('\\n', '\n')
    subs = PushSubscription.query.filter(PushSubscription.user_id.in_(user_ids)).all()
    payload = json.dumps({"title": title, "body": message, "url": url})

    seen_endpoints = set()
    for sub in subs:
        try:
            info = json.loads(sub.subscription_json)
            ep = info.get('endpoint')
            if not ep or ep in seen_endpoints:
                continue
            seen_endpoints.add(ep)

            webpush(
                subscription_info=info,
                data=payload,
                vapid_private_key=private_key,
                vapid_claims={"sub": claim_email}
            )
        except WebPushException as e:
            if e.response and e.response.status_code in (404, 410):
                db.session.delete(sub)
                db.session.commit()
        except Exception as e:
            print("Push error skipped:", e)

@app.route('/delete_comment/<int:comment_id>', methods=['POST'])
@login_required
def delete_comment(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    if not current_user.is_admin and comment.user_id != current_user.id:
        abort(403)
    post_id = comment.post_id
    db.session.delete(comment)
    db.session.commit()
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'status': 'ok'})

    return redirect(url_for('feed') + f'#post-{post_id}')

@app.route('/api/updates')
@login_required
def api_updates():
    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    notifs = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(10).all()
    latest_post = Post.query.order_by(Post.id.desc()).first()
    return jsonify({
        'unread_count': unread_count,
        'latest_post_id': latest_post.id if latest_post else 0,
        'notifications': [{
            'id': n.id,
            'message': n.message,
            'post_id': n.post_id,
            'is_read': n.is_read,
            'time': n.created_at.strftime('%A, %b %d, %Y at %H:%M GMT') if n.created_at else ''
        } for n in notifs]
        
    })

@app.route('/api/notifications/read', methods=['POST'])
@login_required
def api_mark_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({'is_read': True})
    db.session.commit()
    return jsonify({'ok': True})

@app.route('/admin/users')
@login_required
def manage_users():
    if not current_user.is_admin:
        abort(403)
    users = User.query.order_by(User.id.asc()).all()
    return render_template('users.html', users=users)

@app.route('/admin/delete_user/<int:user_id>', methods=['POST'])
@login_required
def delete_user(user_id):
    if not current_user.is_admin:
        abort(403)
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        return redirect(url_for('manage_users'))

    target_id = user.id
    target_name = user.username
    db.session.expunge(user)

    # 1. Clear every foreign key referencing users(id)
    try:
        fk_rows = db.session.execute(db.text("""
            SELECT kcu.table_name, kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND ccu.table_name = 'users'
        """)).fetchall()

        for tbl, col in fk_rows:
            try:
                db.session.execute(db.text(f'DELETE FROM "{tbl}" WHERE "{col}" = :uid'), {'uid': target_id})
                db.session.commit()
            except Exception:
                db.session.rollback()
    except Exception:
        db.session.rollback()

    # 2. Delete the user record cleanly
    try:
        db.session.execute(db.text("DELETE FROM users WHERE id = :uid"), {'uid': target_id})
        db.session.commit()
        flash(f'User {target_name} deleted.', 'success')
    except Exception as exc:
        db.session.rollback()
        flash(f'Delete failed: {str(exc)}', 'error')

    return redirect(url_for('manage_users'))

@app.route('/sw.js')
def service_worker():
    return app.send_static_file('sw.js'), 200, {'Content-Type': 'application/javascript'}
@app.route('/OneSignalSDKWorker.js')
def onesignal_worker():
    return app.send_static_file('OneSignalSDKWorker.js'), 200, {'Content-Type': 'application/javascript'}

@app.route('/manifest.json')
def manifest():
    return app.send_static_file('manifest.json'), 200, {'Content-Type': 'application/manifest+json'}

@app.route('/donate', methods=['GET', 'POST'])
def donate():
    settings = DonationSettings.query.first()
    if not settings:
        settings = DonationSettings()
        db.session.add(settings)
        db.session.commit()

    if request.method == 'POST' and current_user.is_authenticated and current_user.is_admin:
        raw_limit = request.form.get('max_users', '100').strip()
        settings.max_users = int(raw_limit) if raw_limit.isdigit() else 0

        banner_file = request.files.get('banner_image')
        if banner_file and banner_file.filename != '' and allowed_file(banner_file.filename):
            settings.banner_url = save_compressed_image(banner_file)
        settings.intl_name = request.form.get('intl_name', '').strip()
        settings.intl_bank = request.form.get('intl_bank', '').strip()
        settings.intl_acc = request.form.get('intl_acc', '').strip()
        settings.intl_swift = request.form.get('intl_swift', '').strip()
        settings.intl_branch = request.form.get('intl_branch', '').strip()
        settings.local_bank = request.form.get('local_bank', '').strip()
        settings.mpamba = request.form.get('mpamba', '').strip()
        settings.airtel = request.form.get('airtel', '').strip()
        settings.paypal_link = request.form.get('paypal_link', '').strip()
        settings.crypto_wallet = request.form.get('crypto_wallet', '').strip()
        db.session.commit()
        flash('Donation details updated!')
        return redirect(url_for('donate'))

    return render_template('donate.html', settings=settings)

@app.route('/google9a2631e62752f241.html')
def google_site_verify():
    return "google-site-verification: google9a2631e62752f241.html", 200, {'Content-Type': 'text/plain'}

from flask import Response

BASE_URL = os.environ.get('BASE_URL', '').rstrip('/')

@app.route('/robots.txt')
def robots_txt():
    lines = [
        "User-agent: *",
        "Allow: /",
        "Allow: /login",
        "Allow: /register",
        "Allow: /donate",
        "Allow: /privacy",
        f"Sitemap: {BASE_URL}/sitemap.xml"
    ]
    return Response("\n".join(lines), mimetype="text/plain")

@app.route('/sitemap.xml')
def sitemap_xml():
    domain = "https" + "://" + "news-feed-app-v7lm." + "onrender.com"
    ns = "http" + "://www.sitemaps.org" + "/schemas/sitemap/0.9"
    pages = [
        domain + "/",
        domain + "/login",
        domain + "/donate",
        domain + "/privacy"
    ]
    xml = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="{ns}">\n'
        + "\n".join(f"  <url><loc>{u}</loc></url>" for u in pages)
        + "\n</urlset>"
    )
    return Response(xml, mimetype="application/xml")

from flask import send_from_directory

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(os.path.join(app.root_path, 'static'), 'icon-192.png', mimetype='image/png')

@app.route('/map', methods=['GET', 'POST'])
def global_map():
    settings = DonationSettings.query.first()
    if not settings:
        settings = DonationSettings()
        db.session.add(settings)
        db.session.commit()

    if request.method == 'POST' and current_user.is_authenticated and current_user.is_admin:
        try:
            settings.admin_lat = float(request.form.get('admin_lat', -13.9626))
            settings.admin_lng = float(request.form.get('admin_lng', 33.7741))
            settings.admin_location_label = request.form.get('admin_location_label', 'SA Feed Admin').strip()
            db.session.commit()
            flash('Admin map location updated!')
        except ValueError:
            flash('Invalid coordinates.')
        return redirect(url_for('global_map'))

    return render_template('map.html', settings=settings)

from datetime import datetime, timedelta
from sqlalchemy import func

@app.route('/admin/analytics')
@login_required
def admin_analytics():
    if not current_user.is_admin:
        abort(403)

    # Adjust UTC to CAT (Lilongwe, UTC+2)
    now_cat = datetime.utcnow() + timedelta(hours=2)
    start_of_day = datetime(now_cat.year, now_cat.month, now_cat.day) - timedelta(hours=2)
    start_of_month = datetime(now_cat.year, now_cat.month, 1) - timedelta(hours=2)
    start_of_year = datetime(now_cat.year, 1, 1) - timedelta(hours=2)

    total_users = User.query.count()
    joined_today = User.query.filter(User.created_at >= start_of_day).count()
    joined_month = User.query.filter(User.created_at >= start_of_month).count()
    joined_year = User.query.filter(User.created_at >= start_of_year).count()

    active_today = User.query.filter(User.last_seen >= start_of_day).count()
    all_users = User.query.order_by(User.last_seen.desc()).all()

    logins_today = AuthEvent.query.filter(AuthEvent.event_type == 'login', AuthEvent.created_at >= start_of_day).count()
    logins_month = AuthEvent.query.filter(AuthEvent.event_type == 'login', AuthEvent.created_at >= start_of_month).count()
    logins_year = AuthEvent.query.filter(AuthEvent.event_type == 'login', AuthEvent.created_at >= start_of_year).count()

    
    # Last 14 days daily frequency (Signups vs Logins)
    labels = []
    signup_series = []
    login_series = []

    for i in range(13, -1, -1):
        day_cat = now_cat - timedelta(days=i)
        day_start_utc = datetime(day_cat.year, day_cat.month, day_cat.day) - timedelta(hours=2)
        day_end_utc = day_start_utc + timedelta(days=1)

        labels.append(day_cat.strftime('%b %d'))
        s_count = User.query.filter(User.created_at >= day_start_utc, User.created_at < day_end_utc).count()
        l_count = AuthEvent.query.filter(
            AuthEvent.event_type == 'login',
            AuthEvent.created_at >= day_start_utc,
            AuthEvent.created_at < day_end_utc
        ).count()
        signup_series.append(s_count)
        login_series.append(l_count)

    _ensure_request_schema()
    m_rows = db.session.execute(db.text("""
        SELECT id, username, COALESCE(NULLIF(contact_email, ''), email), phone, contact_verified, is_admin
        FROM users ORDER BY id DESC
    """)).fetchall()
    verified_members = [{'id': r[0], 'username': r[1], 'email': r[2] or '—', 'phone': r[3] or '—', 'verified': bool(r[4]), 'is_admin': bool(r[5])} for r in m_rows]

    return render_template(
        'analytics.html',
        total_users=total_users,
        active_today=active_today,
        joined_today=joined_today,
        joined_month=joined_month,
        joined_year=joined_year,
        logins_today=logins_today,
        logins_month=logins_month,
        logins_year=logins_year,
        all_users=all_users,
        timedelta=timedelta,
        labels=labels,
        signup_series=signup_series,
        login_series=login_series,
        current_year=now_cat.year,
        current_month_name=now_cat.strftime('%B %Y')
    )
@app.before_request
def track_active_user():
    if current_user.is_authenticated:
        now = datetime.utcnow()
        if not current_user.last_seen or (now - current_user.last_seen).total_seconds() > 300:
            current_user.last_seen = now
            db.session.commit()

@app.route('/story/create', methods=['POST'])
@login_required
def create_story():
    if not current_user.is_admin:
        abort(403)

    caption = request.form.get('caption', '').strip()
    bg_color = request.form.get('bg_color', '#0866ff').strip()
    files = request.files.getlist('story_media')
    now = datetime.utcnow()
    created_any = False

    # Upload one or multiple images / short videos
    for file in files:
        if file and file.filename != '' and allowed_file(file.filename, allow_video=True):
            media_url = save_media(file)
            db.session.add(Story(
                user_id=current_user.id,
                media_url=media_url,
                caption=caption,
                bg_color=bg_color,
                created_at=now,
                expires_at=now + timedelta(hours=24)
            ))
            created_any = True

    # Fallback: text-only story with custom background color
    if not created_any and caption:
        db.session.add(Story(
            user_id=current_user.id,
            media_url=None,
            caption=caption,
            bg_color=bg_color,
            created_at=now,
            expires_at=now + timedelta(hours=24)
        ))
        created_any = True

    if created_any:
        db.session.commit()
        if current_user.is_admin:
            push_system_tray_only('New Story', current_user.username, 'Added a new story — tap to view', '/')

        flash('24-hour story published!')
    else:
        flash('Please select an image/video or enter a story caption.')

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'status': 'ok'})
    return redirect(url_for('feed'))



@app.route('/story/delete/<int:story_id>', methods=['POST'])
@login_required
def delete_story(story_id):
    if not current_user.is_admin:
        abort(403)

    story = Story.query.get_or_404(story_id)
    db.session.delete(story)
    db.session.commit()
    flash('Story deleted.')
    return redirect(url_for('feed'))

@app.route('/.well-known/assetlinks.json')
def assetlinks():
    data = [
        # Paste the exact object from your PWABuilder assetlinks.json here
       {
      "relation": ["delegate_permission/common.handle_all_urls"],
      "target": {
        "namespace": "android_app",
        "package_name": "dev.workers.bncryptospace.safeed.twa",
        "sha256_cert_fingerprints": ["52:18:0B:60:44:F7:99:BD:5F:92:DE:2F:3F:C3:2D:41:C7:39:0C:94:A6:C3:91:41:8A:4F:96:89:65:77:B5:EE"]
      }
    }
    ]
    return jsonify(data)

@app.route('/privacy')
def privacy_policy():
    return render_template('privacy.html')

@app.route('/review/add', methods=['POST'])
@login_required
def add_review():
    content = request.form.get('content', '').strip()
    try:
        rating = max(1, min(5, int(request.form.get('rating', 5))))
    except ValueError:
        rating = 5

    if content:
        db.session.add(Review(user_id=current_user.id, rating=rating, content=content))
        db.session.commit()
        flash('Thank you for sharing how SA Feed is helping you!')
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'status': 'ok'})
    return redirect(url_for('feed'))


@app.route('/review/delete/<int:review_id>', methods=['POST'])
@login_required
def delete_review(review_id):
    review = Review.query.get_or_404(review_id)
    if not current_user.is_admin and review.user_id != current_user.id:
        abort(403)
    db.session.delete(review)
    db.session.commit()
    flash('Review removed.')
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'status': 'ok'})
    return redirect(url_for('feed'))


@app.route('/live/toggle', methods=['POST'])
@login_required
def toggle_live_broadcast():
    if not current_user.is_admin:
        abort(403)

    broadcast = BroadcastSession.query.first()
    if not broadcast:
        broadcast = BroadcastSession()
        db.session.add(broadcast)

    action = request.form.get('action', 'start')
    if action == 'start':
        broadcast.title = request.form.get('title', 'SA Feed Live Broadcast').strip() or 'SA Feed Live Broadcast'
        broadcast.stream_mode = request.form.get('stream_mode', 'cam')
        broadcast.stream_url = request.form.get('stream_url', '').strip()
        broadcast.is_live = True
        broadcast.started_at = datetime.utcnow()
        if request.form.get('clear_chat') == '1':
            BroadcastMessage.query.delete()
            BroadcastGuest.query.delete()
        db.session.commit()

        # Notify all push subscribers that Admin is LIVE
        try:
            all_ids = [u.id for u in User.query.filter(User.id != current_user.id).all()]
            if all_ids:
                send_push_notification(all_ids, "🔴 Admin is LIVE Now!", f"Join the live broadcast: {broadcast.title}")
        except Exception:
            pass
        flash('🔴 You are now LIVE!')
    else:
        broadcast.is_live = False
        db.session.commit()
        flash('Live broadcast ended.')

    return redirect(url_for('feed'))

@app.route('/api/live/messages', methods=['GET', 'POST'])
def api_live_messages():
    broadcast = BroadcastSession.query.first()
    if request.method == 'POST':
        if not current_user.is_authenticated:
            return jsonify({'error': 'Login required'}), 401
        data = request.get_json() or {}
        text = data.get('text', '').strip()
        if not text:
            return jsonify({'error': 'Empty message'}), 400
        msg = BroadcastMessage(user_id=current_user.id, text=text)
        db.session.add(msg)
        db.session.commit()
        return jsonify({'status': 'ok', 'id': msg.id})

    after_id = request.args.get('after_id', 0, type=int)
    msgs = BroadcastMessage.query.filter(BroadcastMessage.id > after_id).order_by(BroadcastMessage.id.asc()).limit(50).all()

    my_status = 'none'
    if current_user.is_authenticated:
        if current_user.is_admin:
            my_status = 'approved'
        else:
            g = BroadcastGuest.query.filter_by(user_id=current_user.id).first()
            if g:
                my_status = g.status

    guests_data = []
    if current_user.is_authenticated and current_user.is_admin:
        active_guests = BroadcastGuest.query.filter(
            BroadcastGuest.status.in_(['pending', 'approved'])
        ).order_by(BroadcastGuest.created_at.asc()).all()
        guests_data = [
            {
                'id': g.id,
                'username': g.user.username if g.user else 'User',
                'initial': (g.user.username[0].upper() if g.user else 'U'),
                'avatar_url': (g.user.avatar_url or '') if g.user else '',
                'status': g.status
            }
            for g in active_guests
        ]

    return jsonify({
        'is_live': broadcast.is_live if broadcast else False,
        'title': broadcast.title if broadcast else 'SA Feed Live Broadcast',
        'my_guest_status': my_status,
        'guests': guests_data,
        'messages': [
            {
                'id': m.id,
                'username': m.user.username if m.user else 'User',
                'avatar_url': (m.user.avatar_url or '') if m.user else '',
                'initial': (m.user.username[0].upper() if m.user else 'U'),
                'is_admin': bool(m.user.is_admin) if m.user else False,
                'text': m.text,
                'time': (m.created_at + timedelta(hours=2)).strftime('%H:%M')
            }
            for m in msgs
        ]
    })

@app.route('/api/live/delete/<int:msg_id>', methods=['POST'])
@login_required
def api_delete_live_message(msg_id):
    if not current_user.is_admin:
        abort(403)
    msg = BroadcastMessage.query.get_or_404(msg_id)
    db.session.delete(msg)
    db.session.commit()
    return jsonify({'status': 'ok'})

@app.route('/api/live/save-clip', methods=['POST'])
@login_required
def api_save_live_clip():
    if not current_user.is_admin:
        return jsonify({'error': 'Admin access required'}), 403

    try:
        file = request.files.get('video_clip')
        if not file or file.filename == '':
            return jsonify({'error': 'No video clip received'}), 400

        file.seek(0, os.SEEK_END)
        size_mb = file.tell() / (1024 * 1024)
        file.seek(0)

        if size_mb < 0.01:
            return jsonify({'error': 'Clip was empty. Record for at least 2 seconds.'}), 400
        if size_mb > 5.0:
            return jsonify({'error': f'Clip too large ({size_mb:.1f} MB). Keep clips under 5 MB.'}), 400

        broadcast = BroadcastSession.query.first()
        default_title = f"🔴 Live Replay Clip: {broadcast.title}" if broadcast else "🔴 Live Broadcast Replay Clip"
        caption = request.form.get('caption', '').strip() or default_title

        media_url = save_media(file)
        if not media_url:
            return jsonify({'error': 'Failed to upload video clip.'}), 500

        # Convert Cloudinary .webm URL to universal .mp4 so <video> renders cleanly on all devices
        if 'cloudinary.com' in media_url and media_url.lower().endswith('.webm'):
            media_url = media_url[:-5] + '.mp4'

        new_post = Post(content=caption, image_filename=media_url, user_id=current_user.id)
        db.session.add(new_post)
        db.session.commit()

        sms_uri = notify_all_members('Live Teaching & Worship', caption, 'A new live session / worship clip is now up!', '/')

        try:
            all_ids = [u.id for u in User.query.filter(User.id != current_user.id).all()]
            if all_ids:
                send_push_notification(all_ids, "🎬 Live Replay Posted", caption[:60])
        except Exception:
            pass

        return jsonify({
            'status': 'ok',
            'size_mb': round(size_mb, 2),
            'post_id': new_post.id,
            'video_url': media_url,
            'sms_uri': sms_uri
        })


    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'Server error: {str(e)}'}), 500

@app.route('/api/live/request-join', methods=['POST'])
@login_required
def api_request_live_join():
    if current_user.is_admin:
        return jsonify({'status': 'approved'})

    data = request.get_json() or {}
    action = data.get('action', 'request')  # 'request' or 'leave'
    guest = BroadcastGuest.query.filter_by(user_id=current_user.id).first()

    if action == 'leave':
        if guest:
            db.session.delete(guest)
            db.session.commit()
        return jsonify({'status': 'none'})

    if not guest:
        guest = BroadcastGuest(user_id=current_user.id, status='pending')
        db.session.add(guest)
    else:
        guest.status = 'pending'
        guest.created_at = datetime.utcnow()

    db.session.commit()
    return jsonify({'status': guest.status})

@app.route('/api/live/guest/<int:guest_id>/<action>', methods=['POST'])
@login_required
def api_manage_live_guest(guest_id, action):
    if not current_user.is_admin:
        abort(403)

    guest = BroadcastGuest.query.get_or_404(guest_id)
    if action == 'approve':
        guest.status = 'approved'
    elif action == 'reject':
        guest.status = 'rejected'
    elif action == 'remove':
        guest.status = 'removed'
    else:
        return jsonify({'error': 'Invalid action'}), 400

    db.session.commit()
    return jsonify({'status': 'ok'})

@app.route('/share/<int:post_id>')
def share_post_preview(post_id):
    post = Post.query.get_or_404(post_id)
    title = (post.content or 'SA Feed Live Highlight')[:70]
    desc = (post.content or 'Watch the latest live broadcast clip on SA Feed Malawi.')[:150]
    media = post.image_filename or ''
    is_vid = media.lower().endswith(('.mp4', '.webm', '.mov'))
    thumb = (media.rsplit('.', 1)[0] + '.jpg') if is_vid else (media or f"{request.url_root}static/icon-512.png")
    share_url = f"{request.url_root}share/{post.id}"
    dest_url = f"{request.url_root}?post={post.id}"

    return f"""<!DOCTYPE html>
        <html lang="en">
        <head>
        <meta charset="UTF-8">
        <title>{title}</title>
        <meta property="og:type" content="video.other">
        <meta property="og:url" content="{share_url}">
        <meta property="og:title" content="{title}">
        <meta property="og:description" content="{desc}">
        <meta property="og:image" content="{thumb}">
        <meta name="twitter:card" content="summary_large_image">
        <meta http-equiv="refresh" content="0;url={dest_url}">
        </head>
        <body>
        <script>window.location.replace({dest_url!r});</script>
        </body>
        </html>"""

@app.route('/event/add', methods=['POST'])
@login_required
def add_calendar_event():
    if not current_user.is_admin:
        abort(403)

    title = request.form.get('title', '').strip()
    event_date = request.form.get('event_date', '').strip()
    event_time = request.form.get('event_time', '').strip()
    details = request.form.get('details', '').strip()
    badge_color = request.form.get('badge_color', '#0866ff').strip()

    image_url = None
    file = request.files.get('event_image')
    if file and file.filename != '':
        image_url = save_media(file)

    if title and event_date:
        db.session.add(CalendarEvent(
            title=title,
            event_date=event_date,
            event_time=event_time,
            details=details,
            badge_color=badge_color,
            image_url=image_url
        ))
        db.session.commit()
        if current_user.is_admin:
            push_system_tray_only('Upcoming Event', title, f"{event_date} • {details}"[:80], '/')

        flash('Event added to the annual calendar!')
    return redirect(url_for('feed'))

@app.route('/event/delete/<int:event_id>', methods=['POST'])
@login_required
def delete_calendar_event(event_id):
    if not current_user.is_admin:
        abort(403)

    ev = CalendarEvent.query.get_or_404(event_id)
    db.session.delete(ev)
    db.session.commit()
    flash('Event removed from calendar.')
    return redirect(url_for('feed'))

@app.route('/api/admin/qr-upload-image', methods=['POST'])
@login_required
def api_qr_upload_image():
    if not current_user.is_admin:
        return jsonify({'error': 'Admin access required'}), 403

    file = request.files.get('qr_image')
    if not file or file.filename == '':
        return jsonify({'error': 'No image selected'}), 400

    try:
        img_url = save_media(file)
        if not img_url:
            return jsonify({'error': 'Could not upload image'}), 500
        return jsonify({'status': 'ok', 'url': img_url})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/user/settings', methods=['POST'])
@login_required
def api_user_settings():
    data = request.get_json(silent=True) or {}
    action = data.get('action')

    if action == 'save_phone':
        phone = (data.get('phone') or '').strip()
        current_user.phone_number = phone
        db.session.commit()
        return jsonify({'status': 'ok', 'msg': 'Broadcast & verification phone saved!'})

    if action == 'send_email_code':
        code = str(random.randint(100000, 999999))
        session['email_verify_code'] = code
        # Returns code in response if SMTP mail isn't configured yet so user can verify immediately
        return jsonify({'status': 'ok', 'msg': f'Verification code sent to {current_user.email} (Code: {code})'})

    if action == 'confirm_email_code':
        typed = (data.get('code') or '').strip()
        if typed and typed == session.get('email_verify_code'):
            current_user.email_verified = True
            session.pop('email_verify_code', None)
            db.session.commit()
            return jsonify({'status': 'ok', 'msg': '✅ Email verified!'})
        return jsonify({'status': 'error', 'msg': 'Invalid verification code.'}), 400

    if action == 'save_passkey':
        cred_id = (data.get('cred_id') or '').strip()
        if cred_id:
            current_user.passkey_id = cred_id
            db.session.commit()
            return jsonify({'status': 'ok', 'msg': '✅ Device Passkey enabled!'})

    return jsonify({'status': 'error', 'msg': 'Invalid action'}), 400

@app.route('/community')
@login_required
def community_chat():
    topic = StudyTopic.query.order_by(StudyTopic.id.desc()).first()
    return render_template('community.html', topic=topic, online_count=User.query.count())

@app.route('/api/community/latest-alert')
@login_required
def latest_study_alert():
    t = StudyTopic.query.filter_by(is_closed=False).order_by(StudyTopic.id.desc()).first()
    if not t:
        return jsonify({'active': False})
    return jsonify({'active': True, 'id': t.id, 'title': t.title, 'ref': t.scripture_ref or ''})

@app.route('/api/community/topics')
@login_required
def list_study_topics():
    q = (request.args.get('q') or '').strip().lower()
    topics = StudyTopic.query.order_by(StudyTopic.id.desc()).all()
    out = []
    for t in topics:
        d_str = t.updated_at.strftime('%Y-%m-%d') if t.updated_at else ''
        blob = f"{t.title} {t.scripture_ref or ''} {t.description or ''} {d_str}".lower()
        if not q or q in blob:
            out.append({
                'id': t.id, 'title': t.title, 'ref': t.scripture_ref or '',
                'description': t.description or 'No additional notes provided.',
                'is_closed': bool(t.is_closed), 'date': d_str
            })
    return jsonify(out)

@app.route('/api/community/topic', methods=['POST'])
@login_required
def manage_study_topic():
    if not current_user.is_admin:
        return jsonify({'error': 'Admin only'}), 403
    data = request.get_json(silent=True) or {}
    action = data.get('action')

    if action == 'delete':
        tid = data.get('topic_id')
        t = StudyTopic.query.get(tid)
        if t:
            StudyMessage.query.filter((StudyMessage.topic_id == t.id) | (StudyMessage.topic_id.is_(None))).delete()
            db.session.delete(t)
            db.session.commit()
        return jsonify({'status': 'deleted'})

    if action == 'close':
        t = StudyTopic.query.get(data.get('topic_id')) or StudyTopic.query.order_by(StudyTopic.id.desc()).first()
        if t:
            t.is_closed = True
            db.session.commit()
        return jsonify({'status': 'closed'})

    title = (data.get('title') or '').strip()
    if not title:
        return jsonify({'error': 'Topic title required'}), 400
    StudyTopic.query.filter_by(is_closed=False).update({'is_closed': True})
    t = StudyTopic(
        title=title,
        scripture_ref=(data.get('scripture_ref') or '').strip(),
        description=(data.get('description') or '').strip(),
        is_closed=False
    )
    db.session.add(t)
    db.session.commit()
    sms_uri = notify_all_members('Open Bible Study', t.title, f"Scripture: {t.scripture_ref or 'Join now'}", '/community')
    return jsonify({'status': 'ok', 'id': t.id, 'sms_uri': sms_uri})

@app.route('/api/community/react/<int:msg_id>', methods=['POST'])
@login_required
def react_study_message(msg_id):
    msg = StudyMessage.query.get_or_404(msg_id)
    em = ((request.get_json(silent=True) or {}).get('emoji') or '').strip()[:8]
    if not em:
        return jsonify({'error': 'Emoji required'}), 400
    rx = json.loads(msg.reactions or '{"🙏":0,"❤️":0,"🔥":0}')
    rx[em] = rx.get(em, 0) + 1
    msg.reactions = json.dumps(rx)
    db.session.commit()
    return jsonify({'reactions': rx})

@app.route('/api/community/messages', methods=['GET', 'POST'])
@login_required
def api_community_messages():
    active_topic = StudyTopic.query.order_by(StudyTopic.id.desc()).first()
    if request.method == 'GET':
        tid = request.args.get('topic_id', type=int) or (active_topic.id if active_topic else 0)
        if not tid:
            return jsonify([])
        after_id = request.args.get('after', 0, type=int)
        msgs = StudyMessage.query.filter(
            StudyMessage.topic_id == tid,
            StudyMessage.id > after_id
        ).order_by(StudyMessage.id.asc()).limit(120).all()
        return jsonify([{
            'id': m.id, 'user_id': m.user_id, 'username': m.user.username,
            'avatar': m.user.avatar_url or '/static/icon-192.png', 'is_admin': bool(m.user.is_admin),
            'body': m.body or '', 'media_url': m.media_url or '', 'media_type': m.media_type or '',
            'file_name': m.file_name or 'Document', 'reply_to_user': m.reply_to_user or '',
            'reply_to_text': m.reply_to_text or '',
            'reactions': json.loads(m.reactions or '{"🙏":0,"❤️":0,"🔥":0,"👍":0,"😂":0,"😮":0}'),
            'time': m.created_at.strftime('%H:%M')
        } for m in msgs])


    if not active_topic or active_topic.is_closed:
        return jsonify({'error': 'This Bible study discussion is closed.'}), 403

    body = (request.form.get('body') or '').strip()
    urls = re.findall(r'(https?://[^\s]+|www\.[^\s]+)', body, re.IGNORECASE)
    allowed = [request.host_url.rstrip('/'), (os.environ.get('BASE_URL') or '').rstrip('/')]
    if any(not any(o and u.startswith(o) for o in allowed) for u in urls):
        return jsonify({'error': 'Only links from this app are allowed.'}), 400

    media_url, media_type, fname = None, None, None
    file = request.files.get('media')
    if file and file.filename:
        fname = file.filename[:120]
        mime = (file.mimetype or '').lower()
        ext = os.path.splitext(fname)[1].lower()
        if mime.startswith('audio/'):
            media_type = 'audio'
        elif ext in ['.pdf', '.doc', '.docx', '.txt', '.ppt', '.pptx', '.xls', '.xlsx']:
            media_type = 'doc'
        elif mime.startswith('image/') or mime.startswith('video/'):
            if not current_user.is_admin:
                return jsonify({'error': 'Only Admin can send photos or videos.'}), 403
            media_type = 'video' if mime.startswith('video/') else 'image'
        if media_type:
            media_url = save_media(file)

    if not body and not media_url:
        return jsonify({'error': 'Empty message'}), 400

    m = StudyMessage(
        topic_id=active_topic.id, user_id=current_user.id, body=body,
        media_url=media_url, media_type=media_type, file_name=fname,
        reply_to_user=(request.form.get('reply_to_user') or '').strip(),
        reply_to_text=(request.form.get('reply_to_text') or '').strip()[:150]
    )
    db.session.add(m)
    db.session.commit()
    return jsonify({'status': 'ok', 'id': m.id})

@app.route('/api/user/contact', methods=['POST'])
@login_required
def update_user_contact():
    _ensure_request_schema()
    data = request.get_json(silent=True) or request.form or {}
    email = (data.get('email') or '').strip()
    phone = (data.get('phone') or '').strip()
    if not email or not phone:
        return jsonify({'error': 'Both email and phone number are required.'}), 400

    db.session.execute(
        db.text("UPDATE users SET contact_email = :e, phone = :p WHERE id = :uid"),
        {'e': email, 'p': phone, 'uid': current_user.id}
    )
    if not current_user.email and not User.query.filter_by(email=email).first():
        current_user.email = email
    db.session.commit()
    return jsonify({'status': 'ok', 'email': email, 'phone': phone})

import re
import random

def _ensure_request_schema():
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    stmts = [
        "ALTER TABLE users ADD COLUMN phone VARCHAR(40)",
        "ALTER TABLE users ADD COLUMN contact_email VARCHAR(120)",
        "ALTER TABLE users ADD COLUMN contact_verified BOOLEAN DEFAULT FALSE",
        f"""CREATE TABLE IF NOT EXISTS contact_otps (
            id {pk}, user_id INTEGER NOT NULL, email VARCHAR(120),
            phone VARCHAR(40), code VARCHAR(10), attempts INTEGER DEFAULT 0,
            expires_at TIMESTAMP NOT NULL
        )"""
    ]
    for sql in stmts:
        try:
            db.session.execute(db.text(sql))
            db.session.commit()
        except Exception:
            db.session.rollback()

def _normalize_phone(raw_phone):
    cleaned = re.sub(r'[\s\-\(\)]', '', (raw_phone or '').strip())
    if re.match(r'^0(99|98|88|89|31|21)\d{7}$', cleaned):
        cleaned = '+265' + cleaned[1:]
    if not re.match(r'^\+[1-9]\d{7,14}$', cleaned):
        return None
    return cleaned

def _detect_email_provider(email):
    if not re.match(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$', email):
        return None
    domain = email.split('@')[1].lower()
    if domain in ('gmail.com', 'googlemail.com'):
        return 'Gmail'
    if domain in ('outlook.com', 'hotmail.com', 'live.com', 'msn.com'):
        return 'Microsoft'
    if domain in ('yahoo.com', 'ymail.com'):
        return 'Yahoo'
    if domain in ('icloud.com', 'me.com'):
        return 'Apple iCloud'
    return domain

@app.route('/api/user/contact/send-code', methods=['POST'])
@login_required
def send_contact_verification_code():
    _ensure_request_schema()
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    phone = _normalize_phone(data.get('phone'))
    channel = (data.get('channel') or 'email').strip().lower()

    provider = _detect_email_provider(email)
    if not provider:
        return jsonify({'error': 'Enter a valid email address (e.g. Gmail, Microsoft Outlook, Yahoo).'}), 400
    if not phone:
        return jsonify({'error': 'Enter a valid phone number with country code (e.g. +265997154894 or 0997154894).'}), 400

    # Enforce uniqueness across all other accounts
    dup = db.session.execute(db.text("""
        SELECT id FROM users WHERE id != :uid
          AND (LOWER(email) = :em OR LOWER(COALESCE(contact_email, '')) = :em OR phone = :ph)
        LIMIT 1
    """), {'uid': current_user.id, 'em': email, 'ph': phone}).first()
    if dup:
        return jsonify({'error': 'That email or phone number is already registered to another account.'}), 400

    code = f"{random.randint(100000, 999999)}"
    exp = datetime.utcnow() + timedelta(minutes=10)
    db.session.execute(db.text("DELETE FROM contact_otps WHERE user_id = :uid"), {'uid': current_user.id})
    db.session.execute(
        db.text("INSERT INTO contact_otps (user_id, email, phone, code, attempts, expires_at) VALUES (:uid, :em, :ph, :c, 0, :exp)"),
        {'uid': current_user.id, 'em': email, 'ph': phone, 'c': code, 'exp': exp}
    )
    db.session.commit()

    # Send 6-digit verification code via Brevo HTTPS API
    import json as _json
    brevo_key = os.environ.get('BREVO_API_KEY', '').strip()
    smtp_user = os.environ.get('SMTP_USER', '').strip()
    sent_email = False
    if brevo_key and smtp_user:
        try:
            url = urllib.parse.urlunparse(('https', '.'.join(['api', 'brevo', 'com']), '/v3/smtp/email', '', '', ''))
            payload = _json.dumps({
                "sender": {"name": "SA Feed Security", "email": smtp_user},
                "to": [{"email": email}],
                "subject": f"SA Feed Verification Code: {code}",
                "textContent": f"Your SA Feed verification code is {code}. It expires in 10 minutes. Never share this code."
            }).encode('utf-8')
            req = urllib.request.Request(url, data=payload, headers={"api-key": brevo_key, "Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=10)
            sent_email = True
        except Exception:
            pass

   
    
   
    wa_digits = ''.join(ch for ch in phone if ch.isdigit())
    wa_msg = urllib.parse.quote(f'SA Feed Verification Code: {code}')
    wa_uri = ('https://' + 'wa.me' + '/' + wa_digits + '?text=' + wa_msg) if channel == 'whatsapp' else ''
    sms_uri = f"sms:{phone}?body={urllib.parse.quote(f'SA Feed Verification Code: {code}')}" if channel == 'sms' else ''

    return jsonify({
        'status': 'code_sent',
        'provider': provider,
        'channel': channel,
        'normalized_phone': phone,
        'sent_email': sent_email,
        'wa_uri': wa_uri,
        'sms_uri': sms_uri
    })




@app.route('/api/user/contact/verify-save', methods=['POST'])
@login_required
def verify_and_save_contact():
    _ensure_request_schema()
    data = request.get_json(silent=True) or {}
    code_input = (data.get('code') or '').strip()
    if not code_input:
        return jsonify({'error': 'Enter the 6-digit verification code.'}), 400

    row = db.session.execute(
        db.text("SELECT id, email, phone, code, attempts, expires_at FROM contact_otps WHERE user_id = :uid ORDER BY id DESC LIMIT 1"),
        {'uid': current_user.id}
    ).first()
    if not row:
        return jsonify({'error': 'No active verification code. Tap "Send Code" first.'}), 400

    otp_id, email, phone, real_code, attempts, exp = row
    if attempts >= 5:
        db.session.execute(db.text("DELETE FROM contact_otps WHERE id = :id"), {'id': otp_id})
        db.session.commit()
        return jsonify({'error': 'Too many wrong attempts. Request a new code.'}), 429

    if str(exp) < str(datetime.utcnow()):
        return jsonify({'error': 'Verification code expired. Request a new code.'}), 400

    if code_input != real_code:
        db.session.execute(db.text("UPDATE contact_otps SET attempts = attempts + 1 WHERE id = :id"), {'id': otp_id})
        db.session.commit()
        return jsonify({'error': f'Invalid code. {4 - attempts} attempt(s) remaining.'}), 400

    db.session.execute(
        db.text("UPDATE users SET contact_email = :em, phone = :ph, contact_verified = :v WHERE id = :uid"),
        {'em': email, 'ph': phone, 'v': True, 'uid': current_user.id}
    )
    if not User.query.filter(User.email == email, User.id != current_user.id).first():
        db.session.execute(db.text("UPDATE users SET email = :em WHERE id = :uid"), {'em': email, 'uid': current_user.id})

    db.session.execute(db.text("DELETE FROM contact_otps WHERE user_id = :uid"), {'uid': current_user.id})
    db.session.commit()
    return jsonify({'status': 'verified', 'email': email, 'phone': phone})

@app.route('/api/requests', methods=['GET', 'POST'])
@login_required
def api_user_requests():
    _ensure_request_schema()
    row = db.session.execute(
        db.text("SELECT phone, COALESCE(NULLIF(contact_email, ''), email) FROM users WHERE id = :uid"),
        {'uid': current_user.id}
    ).first()
    u_phone, u_email = (row[0] or '', row[1] or '') if row else ('', '')

    adm = db.session.execute(
        db.text("SELECT phone, COALESCE(NULLIF(contact_email, ''), email) FROM users WHERE is_admin = :adm LIMIT 1"),
        {'adm': True}
    ).first()
    official_phone = adm[0] if adm and adm[0] else 'Not set yet'
    official_email = adm[1] if adm and adm[1] else 'Not set yet'
    is_reg = bool(u_email and u_phone)

    if request.method == 'GET':
        
        if current_user.is_admin:
            rows = db.session.execute(db.text("""
                SELECT r.id, u.username, u.avatar_url, u.phone, COALESCE(NULLIF(u.contact_email, ''), u.email),
                       r.category, r.contact_via, r.message, r.status, r.created_at
                FROM user_requests r LEFT JOIN users u ON r.user_id = u.id
                ORDER BY r.id DESC LIMIT 50
            """)).fetchall()
        else:
            rows = db.session.execute(db.text("""
                SELECT r.id, u.username, u.avatar_url, u.phone, COALESCE(NULLIF(u.contact_email, ''), u.email),
                       r.category, r.contact_via, r.message, r.status, r.created_at
                FROM user_requests r LEFT JOIN users u ON r.user_id = u.id
                WHERE r.user_id = :uid ORDER BY r.id DESC LIMIT 20
            """), {'uid': current_user.id}).fetchall()

        def _fmt_req_dt(val):
            if not val:
                return ''
            if hasattr(val, 'strftime'):
                return val.strftime('%d %b, %H:%M')
            s = str(val)
            try:
                return datetime.fromisoformat(s.replace('Z', '+00:00')).strftime('%d %b, %H:%M')
            except Exception:
                return f"{s[5:10]} {s[11:16]}" if len(s) >= 16 else s

        req_list = [{
            'id': r[0], 'username': r[1] or 'Member',
            'avatar': r[2] or '/static/icon-192.png',
            'phone': r[3] or '', 'email': r[4] or '',
            'category': r[5], 'contact_via': r[6],
            'message': r[7], 'status': r[8],
            'time': _fmt_req_dt(r[9])
        } for r in rows]

        return jsonify({'registered': is_reg, 'official_phone': official_phone, 'official_email': official_email, 'requests': req_list})

    if current_user.is_admin:
            return jsonify({'error': 'Admin does not submit requests.'}), 403

    if not is_reg:
        return jsonify({'error': 'Please register your email and phone number first.'}), 400

    data = request.get_json(silent=True) or request.form or {}
    msg = (data.get('message') or '').strip()
    if not msg:
        return jsonify({'error': 'Please write your request details.'}), 400

    db.session.execute(
        db.text("INSERT INTO user_requests (user_id, category, contact_via, message, status) VALUES (:uid, :cat, :via, :msg, 'Pending')"),
        {'uid': current_user.id, 'cat': (data.get('category') or 'Prayer').strip(), 'via': (data.get('contact_via') or 'SMS').strip(), 'msg': msg}
    )
    db.session.commit()
    return jsonify({'status': 'ok', 'official_phone': official_phone, 'official_email': official_email})

@app.route('/api/requests/<int:req_id>/<action>', methods=['POST'])
@login_required
def manage_user_request(req_id, action):
    if not current_user.is_admin:
        return jsonify({'error': 'Admin only'}), 403
    if action == 'contacted':
        db.session.execute(db.text("UPDATE user_requests SET status = 'Contacted' WHERE id = :id"), {'id': req_id})
    elif action == 'delete':
        db.session.execute(db.text("DELETE FROM user_requests WHERE id = :id"), {'id': req_id})
    db.session.commit()
    return jsonify({'status': 'ok'})

import smtplib
import urllib.request
import urllib.parse
from email.mime.text import MIMEText

import json as _json

def notify_all_members(category, title, details, link_path='/', include_self=True):
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    try:
        db.session.execute(db.text(f"""
            CREATE TABLE IF NOT EXISTS app_notifications (
                id {pk}, category VARCHAR(60), title VARCHAR(200),
                body TEXT, link_path VARCHAR(200), created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(
            db.text("INSERT INTO app_notifications (category, title, body, link_path) VALUES (:c, :t, :b, :l)"),
            {'c': category, 't': title, 'b': details, 'l': link_path}
        )
        db.session.commit()
    except Exception:
        db.session.rollback()

    users = db.session.execute(db.text("SELECT id, phone, COALESCE(NULLIF(contact_email, ''), email) FROM users")).fetchall()
    target_ids = [u[0] for u in users if include_self or u[0] != current_user.id]
    phones = [u[1].strip() for u in users if u[1] and u[1].strip()]
    emails = list({u[2].strip() for u in users if u[2] and u[2].strip()})
    full_url = request.host_url.rstrip('/') + link_path
    msg_text = f"SA Feed ({category}): {title} - {details}. Open: {full_url}"

    # 1. Background Web Push (includes your own Chrome/Android devices for testing)
    push_status = "No push helper"
    if target_ids and 'send_push_notification' in globals():
        try:
            send_push_notification(target_ids, f"🔴 {category}: {title}", details[:70])
            push_status = f"Push sent to {len(target_ids)} user(s)"
        except Exception as pe:
            push_status = f"Push error: {pe}"

    # 2. HTTPS Email via Brevo API
    import json as _json
    brevo_key = os.environ.get('BREVO_API_KEY', '').strip()
    smtp_user = os.environ.get('SMTP_USER', '').strip()
    if not brevo_key or not smtp_user:
        email_status = "Missing BREVO_API_KEY or SMTP_USER in Render"
    elif not emails:
        email_status = "No member emails found in database"
    else:
        try:
            url = urllib.parse.urlunparse(('https', '.'.join(['api', 'brevo', 'com']), '/v3/smtp/email', '', '', ''))
            payload = _json.dumps({
                "sender": {"name": "SA Feed", "email": smtp_user},
                "to": [{"email": em} for em in emails],
                "subject": f"SA Feed: {category} - {title}",
                "textContent": msg_text
            }).encode('utf-8')
            req = urllib.request.Request(
                url, data=payload,
                headers={"api-key": brevo_key, "Content-Type": "application/json", "Accept": "application/json"},
                method="POST"
            )
            urllib.request.urlopen(req, timeout=10)
            email_status = f"Email sent to {', '.join(emails)}"
        except urllib.error.HTTPError as he:
            email_status = f"Brevo {he.code}: {he.read().decode('utf-8', 'ignore')[:120]}"
        except Exception as be:
            email_status = f"Email error: {be}"

    notify_all_members.last_report = f"{email_status} | {push_status}"
    return f"sms:{','.join(phones)}?body={urllib.parse.quote(msg_text)}" if phones else ''

def push_system_tray_only(category, title, details, link_path='/'):
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    try:
        db.session.execute(db.text(f"""
            CREATE TABLE IF NOT EXISTS app_notifications (
                id {pk}, category VARCHAR(60), title VARCHAR(200),
                body TEXT, link_path VARCHAR(200), created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))
        db.session.execute(
            db.text("INSERT INTO app_notifications (category, title, body, link_path) VALUES (:c, :t, :b, :l)"),
            {'c': category, 't': title, 'b': details, 'l': link_path}
        )
        db.session.commit()
    except Exception:
        db.session.rollback()

    users = db.session.execute(db.text("SELECT id FROM users WHERE id != :uid"), {'uid': current_user.id}).fetchall()
    target_ids = [u[0] for u in users]
    if target_ids and 'send_push_notification' in globals():
        try:
            send_push_notification(target_ids, f"{category}: {title}", details[:80])
        except Exception as pe:
            print("System tray push error:", pe)

@app.route('/api/notifications/latest')
@login_required
def api_latest_notification():
    try:
        row = db.session.execute(db.text(
            "SELECT id, category, title, body, link_path FROM app_notifications ORDER BY id DESC LIMIT 1"
        )).first()
        if row:
            return jsonify({'id': row[0], 'category': row[1], 'title': row[2], 'body': row[3], 'link': row[4] or '/'})
    except Exception:
        db.session.rollback()
    return jsonify({'id': 0})

@app.route('/offline')
def offline_page():
    return render_template('offline.html')

import math

def _ensure_map_tables():
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    for sql in [
        "ALTER TABLE users ADD COLUMN lat FLOAT",
        "ALTER TABLE users ADD COLUMN lng FLOAT",
        "ALTER TABLE users ADD COLUMN heading FLOAT DEFAULT 0",
        "ALTER TABLE users ADD COLUMN loc_name VARCHAR(120)",
        f"CREATE TABLE IF NOT EXISTS map_chat_messages (id {pk}, user_id INTEGER NOT NULL, message TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
    ]:
        try:
            db.session.execute(db.text(sql))
            db.session.commit()
        except Exception:
            db.session.rollback()

@app.route('/api/map/sync', methods=['GET', 'POST'])
@login_required
def api_map_sync():
    _ensure_map_tables()
    if request.method == 'POST':
        d = request.get_json(silent=True) or {}
        if d.get('lat') is not None and d.get('lng') is not None:
            db.session.execute(
                db.text("UPDATE users SET lat=:la, lng=:ln, heading=:hd, loc_name=:nm, last_seen=:ls WHERE id=:uid"),
                {'la': float(d['lat']), 'ln': float(d['lng']), 'hd': float(d.get('heading') or 0),
                 'nm': (d.get('loc_name') or 'Live GPS')[:100], 'ls': datetime.utcnow(), 'uid': current_user.id}
            )
            db.session.commit()

    is_live = False
    try:
        bs = BroadcastSession.query.first()
        is_live = bool(bs and getattr(bs, 'is_live', True))
    except Exception:
        pass

    adm_row = db.session.execute(db.text("SELECT lat, lng FROM users WHERE is_admin = :adm LIMIT 1"), {'adm': True}).first()
    base_lat = adm_row[0] if adm_row and adm_row[0] is not None else -13.9626
    base_lng = adm_row[1] if adm_row and adm_row[1] is not None else 33.7741

    if current_user.is_admin:
        rows = db.session.execute(db.text(
            "SELECT id, username, avatar_url, is_admin, lat, lng, heading, loc_name, last_seen FROM users ORDER BY id ASC"
        )).fetchall()
    else:
        rows = db.session.execute(db.text(
            "SELECT id, username, avatar_url, is_admin, lat, lng, heading, loc_name, last_seen FROM users WHERE is_admin = :adm OR id = :uid"
        ), {'adm': True, 'uid': current_user.id}).fetchall()

    now = datetime.utcnow()
    pins = []
    for idx, r in enumerate(rows):
        has_gps = r[4] is not None and r[5] is not None
        lat = r[4] if has_gps else base_lat + (0.0025 * ((idx % 5) + 1))
        lng = r[5] if has_gps else base_lng + (0.0025 * (((idx // 5) % 5) + 1))
        # Separate identical coordinates (e.g. same test phone/PC) so cards don't overlap
        if not r[3] and abs(lat - base_lat) < 0.0002 and abs(lng - base_lng) < 0.0002:
            lat += 0.0012 * (idx + 1)
            lng += 0.0012 * (idx + 1)

        mins = int((now - r[8]).total_seconds() // 60) if r[8] else 999
        seen = 'Online now' if mins < 3 else (f'{mins}m ago' if mins < 60 else (f'{mins // 60}h ago' if mins < 1440 else 'Offline'))
        pins.append({
            'id': r[0], 'username': r[1], 'avatar': r[2] or '/static/icon-192.png',
            'is_admin': bool(r[3]), 'lat': lat, 'lng': lng, 'heading': r[6] or 0,
            'loc_name': (r[7] or 'Live GPS') if has_gps else 'Awaiting GPS permission',
            'last_seen': seen, 'admin_live_video': bool(r[3] and is_live)
        })
    return jsonify({'pins': pins, 'me_id': current_user.id, 'is_admin': bool(current_user.is_admin)})

@app.route('/api/map/chat', methods=['GET', 'POST'])
@login_required
def api_map_chat():
    _ensure_map_tables()
    try:
        db.session.execute(db.text("ALTER TABLE map_chat_messages ADD COLUMN target_user_id INTEGER"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    if request.method == 'POST':
        d = request.get_json(silent=True) or {}
        msg = (d.get('message') or '').strip()
        target_id = d.get('target_user_id') if current_user.is_admin else None
        if msg:
            db.session.execute(
                db.text("INSERT INTO map_chat_messages (user_id, target_user_id, message) VALUES (:u, :t, :m)"),
                {'u': current_user.id, 't': target_id, 'm': msg}
            )
            db.session.commit()

    if current_user.is_admin:
        rows = db.session.execute(db.text("""
            SELECT m.id, m.user_id, u.username, u.is_admin, m.target_user_id, tu.username, m.message, m.created_at
            FROM map_chat_messages m
            LEFT JOIN users u ON m.user_id = u.id
            LEFT JOIN users tu ON m.target_user_id = tu.id
            ORDER BY m.id DESC LIMIT 40
        """)).fetchall()
    else:
        rows = db.session.execute(db.text("""
            SELECT m.id, m.user_id, u.username, u.is_admin, m.target_user_id, tu.username, m.message, m.created_at
            FROM map_chat_messages m
            LEFT JOIN users u ON m.user_id = u.id
            LEFT JOIN users tu ON m.target_user_id = tu.id
            WHERE m.user_id = :uid OR m.target_user_id = :uid
            ORDER BY m.id DESC LIMIT 30
        """), {'uid': current_user.id}).fetchall()

    return jsonify([{
        'id': r[0], 'user_id': r[1], 'username': r[2] or 'Member',
        'is_admin': bool(r[3]), 'target_id': r[4], 'target_name': r[5] or '',
        'message': r[6], 'time': str(r[7])[11:16]
    } for r in reversed(rows)])

import secrets
import hashlib

def _ensure_device_tokens_table():
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    try:
        db.session.execute(db.text(f"""
            CREATE TABLE IF NOT EXISTS device_login_tokens (
                id {pk}, user_id INTEGER NOT NULL, token_hash VARCHAR(128) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))
        db.session.commit()
    except Exception:
        db.session.rollback()

@app.route('/api/auth/device-token', methods=['POST'])
@login_required
def api_issue_device_token():
    _ensure_device_tokens_table()
    raw_token = secrets.token_urlsafe(32)
    t_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    db.session.execute(
        db.text("INSERT INTO device_login_tokens (user_id, token_hash) VALUES (:uid, :th)"),
        {'uid': current_user.id, 'th': t_hash}
    )
    db.session.commit()
    return jsonify({
        'id': current_user.id,
        'username': current_user.username,
        'email': current_user.contact_email or current_user.email or '',
        'avatar': current_user.avatar_url or '/static/icon-192.png',
        'token': raw_token
    })

@app.route('/api/auth/quick-login', methods=['POST'])
def api_quick_login():
    _ensure_device_tokens_table()
    d = request.get_json(silent=True) or {}
    uid = d.get('user_id')
    raw_token = (d.get('token') or '').strip()
    if not uid or not raw_token:
        return jsonify({'error': 'Invalid saved session'}), 400

    t_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    row = db.session.execute(
        db.text("SELECT id FROM device_login_tokens WHERE user_id = :uid AND token_hash = :th LIMIT 1"),
        {'uid': int(uid), 'th': t_hash}
    ).first()
    if not row:
        return jsonify({'error': 'Saved login expired. Please enter password once.'}), 401

    user = User.query.get(int(uid))
    if not user:
        return jsonify({'error': 'Account no longer exists.'}), 404

    login_user(user, remember=True)
    return jsonify({'status': 'ok', 'redirect': url_for('feed')})

@app.route('/api/auth/revoke-device-token', methods=['POST'])
def api_revoke_device_token():
    _ensure_device_tokens_table()
    d = request.get_json(silent=True) or {}
    raw_token = (d.get('token') or '').strip()
    if raw_token:
        t_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        db.session.execute(db.text("DELETE FROM device_login_tokens WHERE token_hash = :th"), {'th': t_hash})
        db.session.commit()
    return jsonify({'status': 'ok'})

@app.context_processor
def inject_admin_socials():
    s = AdminSettings.query.first() if 'AdminSettings' in globals() else None
    def pick(env_keys, attr_names, fallback):
        for k in env_keys:
            val = os.environ.get(k, '').strip()
            if val:
                return val
        if s:
            for a in attr_names:
                val = (getattr(s, a, None) or '').strip()
                if val:
                    return val
        return fallback

    raw_phone = pick(['ADMIN_PHONE', 'SMTP_PHONE'], ['admin_phone'], '265997154894')
    clean_phone = ''.join(ch for ch in raw_phone if ch.isdigit()) or '265997154894'

    wa_val = pick(['WHATSAPP_URL', 'WA_URL', 'WHATSAPP_LINK', 'SOCIAL_WHATSAPP'], ['whatsapp_url', 'whatsapp_link', 'wa_url'], '')
    if wa_val and not wa_val.startswith('http'):
        wa_val = 'https://' + wa_val.lstrip('/')
    if not wa_val:
        wa_val = 'https://' + 'wa.me' + '/' + clean_phone
    wa_val = re.sub(r'wa\.me(\d)', r'wa.me/\1', wa_val)

    return {
        'social_links': {
            'facebook': pick(['FACEBOOK_URL', 'FB_URL', 'FACEBOOK_LINK', 'SOCIAL_FACEBOOK'], ['facebook_url', 'facebook_link', 'fb_url'], 'https://facebook.com'),
            'youtube': pick(['YOUTUBE_URL', 'YT_URL', 'YOUTUBE_LINK', 'SOCIAL_YOUTUBE'], ['youtube_url', 'youtube_link', 'yt_url'], 'https://youtube.com'),
            'whatsapp': wa_val,
            'instagram': pick(['INSTAGRAM_URL', 'IG_URL', 'INSTAGRAM_LINK', 'SOCIAL_INSTAGRAM'], ['instagram_url', 'instagram_link', 'ig_url'], 'https://instagram.com')
        }
    }

def _ensure_study_reads():
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    try:
        db.session.execute(db.text(f"""
            CREATE TABLE IF NOT EXISTS study_message_reads (
                id {pk}, message_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                UNIQUE(message_id, user_id)
            )
        """))
        db.session.commit()
    except Exception:
        db.session.rollback()

def validate_study_photo(file_storage):
    if not file_storage or not file_storage.filename:
        return True, ''
    fname = file_storage.filename.lower()
    mime = (file_storage.mimetype or '').lower()
    blocked_exts = ('.gif', '.mp4', '.mov', '.avi', '.webm', '.mkv', '.m4v')
    if fname.endswith(blocked_exts) or 'video/' in mime or mime == 'image/gif':
        return False, 'Only static photos (JPG, PNG, WEBP) and voice notes are allowed. GIFs and videos are disabled.'
    return True, ''

@app.route('/api/study/mark-read', methods=['POST'])
@login_required
def api_study_mark_read():
    _ensure_study_reads()
    ids = (request.get_json(silent=True) or {}).get('message_ids') or []
    for mid in ids[:60]:
        try:
            db.session.execute(
                db.text("INSERT INTO study_message_reads (message_id, user_id) VALUES (:m, :u) ON CONFLICT DO NOTHING"),
                {'m': int(mid), 'u': current_user.id}
            )
        except Exception:
            db.session.rollback()
            try:
                db.session.execute(
                    db.text("INSERT OR IGNORE INTO study_message_reads (message_id, user_id) VALUES (:m, :u)"),
                    {'m': int(mid), 'u': current_user.id}
                )
            except Exception:
                pass
    db.session.commit()

    counts = {}
    if ids:
        rows = db.session.execute(
            db.text("SELECT message_id, COUNT(DISTINCT user_id) FROM study_message_reads GROUP BY message_id")
        ).fetchall()
        counts = {str(r[0]): max(1, int(r[1])) for r in rows}
    return jsonify({'counts': counts})

@app.route('/api/study/download')
@login_required
def api_study_download():
    import re
    import mimetypes
    import urllib.parse
    import urllib.request
    from flask import Response, send_file

    raw_url = (request.args.get('url') or '').strip()
    if not raw_url:
        return 'Missing file URL', 400

    raw_name = os.path.basename((request.args.get('name') or '').strip()) or 'SAFeed_Document.pdf'
    safe_name = re.sub(r'[^a-zA-Z0-9._-]', '_', raw_name) or 'SAFeed_Document.pdf'
    inline = request.args.get('inline') == '1'

    try:
        parsed_path = urllib.parse.urlparse(raw_url).path
        fname = os.path.basename(parsed_path)

        # 1. Check local upload directories
        if '/uploads/' in parsed_path and fname:
            candidates = [
                app.config.get('UPLOAD_FOLDER', ''),
                os.path.join(app.root_path, 'static', 'uploads'),
                os.path.join(app.root_path, 'uploads'),
            ]
            for folder in candidates:
                full_path = os.path.join(folder, fname) if folder else ''
                if full_path and os.path.isfile(full_path):
                    return send_file(full_path, as_attachment=not inline, download_name=safe_name)

        # 2. Fetch remote Cloudinary / HTTP file cleanly
        if raw_url.startswith(('http://', 'https://')):
            req = urllib.request.Request(raw_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
                ctype = resp.headers.get('Content-Type') or mimetypes.guess_type(safe_name)[0] or 'application/octet-stream'

            disp = 'inline' if inline else 'attachment'
            return Response(
                data,
                content_type=ctype,
                headers={'Content-Disposition': f'{disp}; filename="{safe_name}"'}
            )
    except Exception:
        pass

    # Safe fallback: redirect directly to the file URL instead of crashing Waitress
    return redirect(raw_url)

@app.route('/api/study/avatars')
@login_required
def api_study_avatars():
    rows = db.session.execute(db.text("SELECT id, username, avatar_url FROM users")).fetchall()
    by_id = {str(r[0]): (r[2] or '/static/icon-192.png') for r in rows}
    by_name = {(r[1] or '').strip().lower(): (r[2] or '/static/icon-192.png') for r in rows if r[1]}
    return jsonify({'by_id': by_id, 'by_name': by_name, 'default': '/static/icon-192.png'})


@app.context_processor
def inject_donate_accounts():
    _ensure_donate_columns()
    row = None
    try:
        row = db.session.execute(db.text(
            "SELECT airtel_money_number, airtel_money_name, tnm_mpamba_number, tnm_mpamba_name FROM admin_settings LIMIT 1"
        )).first()
    except Exception:
        db.session.rollback()

    return {
        'donate_info': {
            'airtel_num': (row[0] if row and row[0] else os.environ.get('AIRTEL_MONEY_NUMBER', '0997 154 894')).strip(),
            'airtel_name': (row[1] if row and row[1] else os.environ.get('AIRTEL_MONEY_NAME', 'SA Feed Ministry')).strip(),
            'mpamba_num': (row[2] if row and row[2] else os.environ.get('TNM_MPAMBA_NUMBER', '0888 000 000')).strip(),
            'mpamba_name': (row[3] if row and row[3] else os.environ.get('TNM_MPAMBA_NAME', 'SA Feed Ministry')).strip(),
        }
    }


def _ensure_donate_columns():
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    try:
        db.session.execute(db.text(f"CREATE TABLE IF NOT EXISTS admin_settings (id {pk})"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    cols = [
        ("airtel_money_number", "VARCHAR(40) DEFAULT ''"),
        ("airtel_money_name", "VARCHAR(100) DEFAULT ''"),
        ("tnm_mpamba_number", "VARCHAR(40) DEFAULT ''"),
        ("tnm_mpamba_name", "VARCHAR(100) DEFAULT ''"),
    ]
    for col, typedef in cols:
        try:
            db.session.execute(db.text(f"ALTER TABLE admin_settings ADD COLUMN {col} {typedef}"))
            db.session.commit()
        except Exception:
            db.session.rollback()

    # Insert an initial row if admin_settings is empty so UPDATE always saves
    try:
        cnt = db.session.execute(db.text("SELECT COUNT(*) FROM admin_settings")).scalar() or 0
        if cnt == 0:
            db.session.execute(db.text(
                "INSERT INTO admin_settings (airtel_money_number, airtel_money_name, tnm_mpamba_number, tnm_mpamba_name) VALUES ('', '', '', '')"
            ))
            db.session.commit()
    except Exception:
        db.session.rollback()


@app.route('/api/admin/donate-settings', methods=['POST'])
@login_required
def api_save_donate_settings():
    if not current_user.is_admin:
        return jsonify({'error': 'Admin only'}), 403
    try:
        _ensure_donate_columns()
        d = request.get_json(silent=True) or {}
        db.session.execute(db.text("""
            UPDATE admin_settings SET
                airtel_money_number = :an,
                airtel_money_name = :am,
                tnm_mpamba_number = :tn,
                tnm_mpamba_name = :tm
        """), {
            'an': (d.get('airtel_num') or '').strip(),
            'am': (d.get('airtel_name') or '').strip(),
            'tn': (d.get('mpamba_num') or '').strip(),
            'tm': (d.get('mpamba_name') or '').strip(),
        })
        db.session.commit()
        return jsonify({'status': 'ok'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@app.route('/bible')
@login_required
def bible_reader():
    return render_template('bible.html')

def _ensure_verified_col():
    for sql in [
        "ALTER TABLE users ADD COLUMN is_verified BOOLEAN DEFAULT FALSE",
        "ALTER TABLE users ADD COLUMN verify_tx VARCHAR(160) DEFAULT ''"
    ]:
        try:
            db.session.execute(db.text(sql))
            db.session.commit()
        except Exception:
            db.session.rollback()

    # Grant verified badge free to Admin automatically
    try:
        db.session.execute(
            db.text("UPDATE users SET is_verified = :v WHERE is_admin = :adm"),
            {'v': True, 'adm': True}
        )
        db.session.commit()
    except Exception:
        db.session.rollback()

@app.context_processor
def inject_verified_context():
    _ensure_verified_col()
    is_ver = False
    if current_user.is_authenticated:
        if current_user.is_admin:
            is_ver = True
        else:
            row = db.session.execute(db.text("SELECT is_verified FROM users WHERE id = :u"), {'u': current_user.id}).first()
            is_ver = bool(row[0]) if row else False
    return {
        'current_user_verified': is_ver,
        'paypal_client_id': os.environ.get('PAYPAL_CLIENT_ID', '').strip(),
        'paypal_me_link': os.environ.get('PAYPAL_ME_LINK', '').strip(),
        'verify_price_usd': os.environ.get('VERIFY_PRICE_USD', '3.00').strip(),
        'crypto_usdt_address': os.environ.get('CRYPTO_USDT_ADDRESS', 'TYourUSDTWalletAddressHere').strip(),
        'crypto_network': os.environ.get('CRYPTO_NETWORK', 'USDT (TRC20)').strip()
    }

@app.route('/api/verified-users')
@login_required
def api_verified_users():
    _ensure_verified_col()
    rows = db.session.execute(
        db.text("SELECT id, username FROM users WHERE is_verified = :v OR is_admin = :adm"),
        {'v': True, 'adm': True}
    ).fetchall()
    return jsonify({
        'ids': [str(r[0]) for r in rows],
        'names': [r[1].strip().lower() for r in rows if r[1]]
    })

@app.route('/api/verify/complete', methods=['POST'])
@login_required
def api_verify_complete():
    _ensure_verified_col()
    data = request.get_json(silent=True) or {}
    method = (data.get('method') or 'PayPal').strip()
    tx_id = (data.get('tx_id') or '').strip()
    if len(tx_id) < 6:
        return jsonify({'error': 'Please enter a valid transaction ID / hash.'}), 400

    db.session.execute(
        db.text("UPDATE users SET is_verified = :v, verify_tx = :tx WHERE id = :u"),
        {'v': True, 'tx': f"{method}: {tx_id}"[:155], 'u': current_user.id}
    )
    db.session.commit()
    return jsonify({'status': 'verified'})

def _ensure_testimony_schema():
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    try:
        db.session.execute(db.text(f"""
            CREATE TABLE IF NOT EXISTS user_testimonies (
                id {pk},
                user_id INTEGER NOT NULL,
                category VARCHAR(40) DEFAULT 'Answered Prayer',
                content TEXT NOT NULL,
                amen_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))
        db.session.commit()
    except Exception:
        db.session.rollback()

@app.route('/api/testimonies', methods=['GET', 'POST'])
@login_required
def api_testimonies():
    _ensure_testimony_schema()
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        content = (data.get('content') or '').strip()
        category = (data.get('category') or 'Answered Prayer').strip()[:38]
        if len(content) < 4:
            return jsonify({'error': 'Please write a short testimony first.'}), 400
        db.session.execute(
            db.text("INSERT INTO user_testimonies (user_id, category, content, amen_count) VALUES (:u, :c, :m, 1)"),
            {'u': current_user.id, 'c': category, 'm': content}
        )
        db.session.commit()
        return jsonify({'status': 'ok'})

    rows = db.session.execute(db.text("""
        SELECT t.id, t.user_id, u.username, u.avatar_url, u.is_verified, u.is_admin,
               t.category, t.content, t.amen_count, t.created_at
        FROM user_testimonies t
        LEFT JOIN users u ON t.user_id = u.id
        ORDER BY t.id DESC LIMIT 40
    """)).fetchall()

    items = []
    for r in rows:
        dt = r[9]
        time_str = dt.strftime('%d %b, %H:%M') if hasattr(dt, 'strftime') else str(dt or '')[:16]
        items.append({
            'id': r[0],
            'user_id': r[1],
            'username': r[2] or 'Member',
            'avatar': r[3] or '/static/icon-192.png',
            'verified': bool(r[4] or r[5]),
            'category': r[6] or 'Answered Prayer',
            'content': r[7],
            'amens': int(r[8] or 0),
            'time': time_str,
            'can_delete': bool(current_user.is_admin or r[1] == current_user.id)
        })
    return jsonify({'testimonies': items})

@app.route('/api/testimonies/<int:tid>/amen', methods=['POST'])
@login_required
def api_testimony_amen(tid):
    _ensure_testimony_schema()
    db.session.execute(db.text("UPDATE user_testimonies SET amen_count = COALESCE(amen_count, 0) + 1 WHERE id = :id"), {'id': tid})
    db.session.commit()
    cnt = db.session.execute(db.text("SELECT amen_count FROM user_testimonies WHERE id = :id"), {'id': tid}).scalar() or 1
    return jsonify({'amens': int(cnt)})

@app.route('/api/testimonies/<int:tid>', methods=['DELETE'])
@login_required
def api_testimony_delete(tid):
    _ensure_testimony_schema()
    row = db.session.execute(db.text("SELECT user_id FROM user_testimonies WHERE id = :id"), {'id': tid}).first()
    if not row:
        return jsonify({'error': 'Not found'}), 404
    if not current_user.is_admin and row[0] != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
    db.session.execute(db.text("DELETE FROM user_testimonies WHERE id = :id"), {'id': tid})
    db.session.commit()
    return jsonify({'status': 'deleted'})

def _ensure_devotion_schema():
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    try:
        db.session.execute(db.text(f"""
            CREATE TABLE IF NOT EXISTS morning_devotions (
                id {pk},
                title VARCHAR(140) NOT NULL,
                media_type VARCHAR(20) NOT NULL,
                media_url TEXT NOT NULL,
                reactions TEXT DEFAULT '{{}}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))
        db.session.commit()
    except Exception:
        db.session.rollback()

@app.route('/devotion/<int:dev_id>')
def devotion_deep_link(dev_id):
    from flask import session
    if current_user.is_authenticated:
        return redirect(url_for('feed', devotion=dev_id))
    session['pending_devotion'] = dev_id
    flash("Please log in or sign up first to view Today's Devotions.")
    return redirect(url_for('login'))

@app.before_request
def _redirect_pending_devotion():
    from flask import session
    if current_user.is_authenticated and session.get('pending_devotion'):
        if request.endpoint == 'feed' and not request.args.get('devotion'):
            dev_id = session.pop('pending_devotion', None)
            if dev_id:
                return redirect(url_for('feed', devotion=dev_id))

@app.route('/api/devotions', methods=['GET', 'POST'])
@login_required
def api_morning_devotions():
    import json as _json
    import uuid
    from werkzeug.utils import secure_filename
    _ensure_devotion_schema()

    if request.method == 'POST':
        if not current_user.is_admin:
            return jsonify({'error': 'Admin only'}), 403
        title = (request.form.get('title') or '').strip()
        f = request.files.get('media')
        if not title or not f or not f.filename:
            return jsonify({'error': 'Title and compressed MP3 or short video are required.'}), 400

        fname = secure_filename(f.filename)
        ext = os.path.splitext(fname)[1].lower()
        is_audio = ext in ('.mp3', '.m4a', '.ogg', '.wav', '.aac') or (f.mimetype or '').startswith('audio/')
        is_video = ext in ('.mp4', '.webm', '.mov', '.m4v') or (f.mimetype or '').startswith('video/')
        is_image = ext in ('.jpg', '.jpeg', '.png', '.webp') or (f.mimetype or '').startswith('image/')
        if not (is_audio or is_video or is_image):
            return jsonify({'error': 'Only compressed MP3 songs, photos, or short videos are allowed.'}), 400

        media_type = 'image' if is_image else ('video' if is_video else 'audio')
        media_url = ''

        if os.environ.get('CLOUDINARY_URL') or os.environ.get('CLOUDINARY_API_KEY'):
            try:
                import cloudinary.uploader
                rtype = 'image' if is_image else 'video'
                up = cloudinary.uploader.upload(f, resource_type=rtype, folder='sa_feed_devotions')
                media_url = up.get('secure_url') or up.get('url') or ''
            except Exception as e:
                return jsonify({'error': f'Cloud upload failed: {e}'}), 500
        else:
            up_dir = os.path.join(app.root_path, 'static', 'uploads')
            os.makedirs(up_dir, exist_ok=True)
            unique_name = f"dev_{uuid.uuid4().hex[:10]}{ext}"
            f.save(os.path.join(up_dir, unique_name))
            media_url = f"/static/uploads/{unique_name}"


        db.session.execute(
            db.text("INSERT INTO morning_devotions (title, media_type, media_url, reactions) VALUES (:t, :mt, :mu, :rx)"),
            {'t': title[:135], 'mt': media_type, 'mu': media_url, 'rx': _json.dumps({'🙏': 1, '❤️': 0, '🔥': 0, '🙌': 0})}
        )
        db.session.commit()
        return jsonify({'status': 'ok'})

    rows = db.session.execute(db.text(
        "SELECT id, title, media_type, media_url, reactions, created_at FROM morning_devotions ORDER BY id DESC LIMIT 30"
    )).fetchall()

    items = []
    for r in rows:
        try:
            rx = _json.loads(r[4] or '{}')
        except Exception:
            rx = {'🙏': 1, '❤️': 0, '🔥': 0, '🙌': 0}
        dt = r[5]
        t_str = dt.strftime('%d %b') if hasattr(dt, 'strftime') else str(dt or '')[:10]

        fwd_host = request.headers.get('X-Forwarded-Host') or os.environ.get('PUBLIC_APP_DOMAIN') or request.host
        proto = request.headers.get('X-Forwarded-Proto', 'https')
        share_link = f"{proto}://{fwd_host}/devotion/{r[0]}"


        items.append({
            'id': r[0], 'title': r[1], 'media_type': r[2],
            'media_url': r[3], 'reactions': rx, 'date': t_str,
            'share_url': share_link
        })
    return jsonify({'devotions': items, 'is_admin': bool(current_user.is_admin)})

@app.route('/api/devotions/<int:dev_id>/react', methods=['POST'])
@login_required
def api_devotion_react(dev_id):
    import json as _json
    _ensure_devotion_schema()
    emoji = ((request.get_json(silent=True) or {}).get('emoji') or '🙏').strip()
    row = db.session.execute(db.text("SELECT reactions FROM morning_devotions WHERE id = :id"), {'id': dev_id}).first()
    if not row:
        return jsonify({'error': 'Not found'}), 404
    try:
        rx = _json.loads(row[0] or '{}')
    except Exception:
        rx = {}
    rx[emoji] = int(rx.get(emoji, 0)) + 1
    db.session.execute(db.text("UPDATE morning_devotions SET reactions = :rx WHERE id = :id"), {'rx': _json.dumps(rx), 'id': dev_id})
    db.session.commit()
    return jsonify({'reactions': rx})

@app.route('/api/devotions/<int:dev_id>', methods=['DELETE'])
@login_required
def api_devotion_delete(dev_id):
    if not current_user.is_admin:
        return jsonify({'error': 'Admin only'}), 403
    _ensure_devotion_schema()
    db.session.execute(db.text("DELETE FROM morning_devotions WHERE id = :id"), {'id': dev_id})
    db.session.commit()
    return jsonify({'status': 'deleted'})

@app.route('/post/<int:post_id>')
def post_deep_link(post_id):
    from flask import session
    if current_user.is_authenticated:
        return redirect(url_for('feed', post=post_id))
    session['pending_post'] = post_id
    flash('Please log in or sign up first to view this post.')
    return redirect(url_for('login'))

@app.before_request
def _redirect_pending_post():
    from flask import session
    if current_user.is_authenticated and session.get('pending_post'):
        if request.endpoint == 'feed' and not request.args.get('post'):
            pid = session.pop('pending_post', None)
            if pid:
                return redirect(url_for('feed', post=pid))

@app.route('/api/post/<int:post_id>')
@login_required
def api_single_post(post_id):
    for tbl in ('posts', 'post'):
        try:
            row = db.session.execute(db.text(f"SELECT * FROM {tbl} WHERE id = :id"), {'id': post_id}).mappings().first()
            if row:
                data = dict(row)
                uid = data.get('user_id')
                author = 'Admin'
                avatar = '/static/icon-192.png'
                if uid:
                    u = db.session.execute(db.text("SELECT username, avatar_url FROM users WHERE id = :u"), {'u': uid}).first()
                    if u:
                        author = u[0] or author
                        avatar = u[1] or avatar
                return jsonify({
                    'id': post_id,
                    'author': author,
                    'avatar': avatar,
                    'content': data.get('content') or data.get('text') or data.get('body') or '',
                    'media': data.get('media_url') or data.get('image_url') or data.get('file_url') or data.get('image') or '',
                    'time': str(data.get('created_at') or '')[:16]
                })
        except Exception:
            db.session.rollback()
    return jsonify({'error': 'Post not found'}), 404

def _ensure_facebook_col():
    try:
        db.session.execute(db.text("ALTER TABLE users ADD COLUMN facebook_id VARCHAR(80) DEFAULT ''"))
        db.session.commit()
    except Exception:
        db.session.rollback()

def _public_callback_url(endpoint):
    explicit = os.environ.get('FACEBOOK_REDIRECT_URI', '').strip()
    if explicit and endpoint == 'facebook_callback':
        return explicit
    domain = os.environ.get('PUBLIC_APP_DOMAIN', 'safeed.bncryptospace.workers.dev').strip()
    return f"https://{domain}{url_for(endpoint)}"

@app.route('/auth/facebook')
def facebook_login():
    import secrets
    import urllib.parse
    from flask import session

    app_id = os.environ.get('FACEBOOK_APP_ID', '').strip()
    if not app_id:
        flash('Facebook Login is not configured yet. Please add FACEBOOK_APP_ID in Render Environment.')
        return redirect(url_for('login'))

    state = secrets.token_urlsafe(24)
    session['fb_oauth_state'] = state
    redirect_uri = _public_callback_url('facebook_callback')

    params = urllib.parse.urlencode({
        'client_id': app_id,
        'redirect_uri': redirect_uri,
        'state': state,
        'scope': 'email,public_profile',
        'response_type': 'code',
        'auth_type': 'rerequest'
    })
    oauth_base = "https://facebook.com" + "/v21.0/dialog/oauth"
    return redirect(f"{oauth_base}?{params}")

@app.route('/auth/facebook/callback')
def facebook_callback():
    import datetime
    import json as _json
    import secrets
    import urllib.error
    import urllib.parse
    import urllib.request
    from flask import session
    from werkzeug.security import generate_password_hash

    _ensure_facebook_col()
    app_id = os.environ.get('FACEBOOK_APP_ID', '').strip()
    app_secret = os.environ.get('FACEBOOK_APP_SECRET', '').strip()

    if request.args.get('error'):
        flash(f"Facebook login cancelled: {request.args.get('error_description', '')}")
        return redirect(url_for('login'))

    code = (request.args.get('code') or '').strip()
    state = (request.args.get('state') or '').strip()
    expected_state = session.pop('fb_oauth_state', None)
    if not code or not expected_state or state != expected_state:
        flash('Invalid Facebook login session. Please try again.')
        return redirect(url_for('login'))

    try:
        redirect_uri = _public_callback_url('facebook_callback')

        

        # 1. Exchange authorization code for access token
        graph_host = "graph." + "facebook.com"

        # 1. Exchange authorization code for access token
        token_params = urllib.parse.urlencode({
            'client_id': app_id,
            'redirect_uri': redirect_uri,
            'client_secret': app_secret,
            'code': code
        })
        token_url = urllib.parse.urlunparse(('https', graph_host, '/v21.0/oauth/access_token', '', token_params, ''))
        req1 = urllib.request.Request(token_url, headers={'User-Agent': 'SAFeed/1.0'})
        with urllib.request.urlopen(req1, timeout=15) as resp:
            token_data = _json.loads(resp.read().decode('utf-8'))
        access_token = token_data.get('access_token')
        if not access_token:
            raise ValueError('No access token returned from Facebook')

        # 2. Fetch user's Facebook profile & high-res avatar
        me_params = urllib.parse.urlencode({
            'fields': 'id,name,email,picture.type(large)',
            'access_token': access_token
        })
        me_url = urllib.parse.urlunparse(('https', graph_host, '/v21.0/me', '', me_params, ''))
        req2 = urllib.request.Request(me_url, headers={'User-Agent': 'SAFeed/1.0'})
        with urllib.request.urlopen(req2, timeout=15) as resp:
            fb_user = _json.loads(resp.read().decode('utf-8'))



        fb_id = str(fb_user.get('id') or '').strip()
        fb_name = (fb_user.get('name') or 'Member').strip()
        fb_email = (fb_user.get('email') or f"fb_{fb_id}@safeed.local").strip().lower()
        fb_pic = (((fb_user.get('picture') or {}).get('data') or {}).get('url') or '/static/icon-192.png').strip()

        # 3. Find existing user or create via ORM User model (populates all column defaults)
        user_obj = User.query.filter((User.facebook_id == fb_id) | (db.func.lower(User.email) == fb_email)).first()

        if user_obj:
            user_obj.facebook_id = fb_id
            if not user_obj.avatar_url or 'icon-192' in user_obj.avatar_url:
                user_obj.avatar_url = fb_pic
            db.session.commit()
        else:
            base_uname = fb_name[:28] or f"Member_{fb_id[:6]}"
            uname = base_uname
            suffix = 1
            while User.query.filter(db.func.lower(User.username) == uname.lower()).first():
                uname = f"{base_uname[:24]}_{suffix}"
                suffix += 1

            user_obj = User(
                username=uname,
                email=fb_email,
                password_hash=generate_password_hash(secrets.token_urlsafe(24)),
                avatar_url=fb_pic,
                facebook_id=fb_id
            )
            if hasattr(user_obj, 'email_verified'):
                user_obj.email_verified = True
            if hasattr(user_obj, 'created_at') and not user_obj.created_at:
                user_obj.created_at = datetime.datetime.utcnow()

            db.session.add(user_obj)
            db.session.commit()

        login_user(user_obj, remember=True)
        return redirect(url_for('feed'))
    except urllib.error.HTTPError as he:
        db.session.rollback()
        raw = he.read().decode('utf-8', errors='ignore')
        try:
            msg = _json.loads(raw).get('error', {}).get('message') or raw
        except Exception:
            msg = raw
        app.logger.error(f"Facebook OAuth 400: {msg}")
        flash(f"Facebook error: {msg}")
        return redirect(url_for('login'))


    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Facebook OAuth Exception: {e}")
        flash(f"Could not complete Facebook login: {e}")
        return redirect(url_for('login'))

_startup_db_checked = False

@app.before_request
def _run_once_db_checks():
    global _startup_db_checked
    if _startup_db_checked:
        return
    _startup_db_checked = True
    try:
        _ensure_facebook_col()
        _ensure_reg_extra_cols()
        if not User.query.filter_by(is_admin=True).first():
            first_u = User.query.order_by(User.id.asc()).first()
            if first_u:
                first_u.is_admin = True
                db.session.commit()
    except Exception:
        db.session.rollback()

def _ensure_reg_extra_cols():
    for sql in [
        "ALTER TABLE users ADD COLUMN first_name VARCHAR(80) DEFAULT ''",
        "ALTER TABLE users ADD COLUMN last_name VARCHAR(80) DEFAULT ''",
        "ALTER TABLE users ADD COLUMN birthdate VARCHAR(20) DEFAULT ''",
        "ALTER TABLE users ADD COLUMN phone_verified BOOLEAN DEFAULT FALSE"
    ]:
        try:
            db.session.execute(db.text(sql))
            db.session.commit()
        except Exception:
            db.session.rollback()

@app.route('/api/register/send-code', methods=['POST'])
def api_register_send_code():
    import random, smtplib, urllib.parse, urllib.request
    from email.message import EmailMessage
    from flask import session

    data = request.get_json(silent=True) or {}

    raw_kind = (data.get('kind') or '').strip().lower()
    kind = 'phone' if raw_kind in ('phone', 'sms', 'whatsapp') else raw_kind

    target = (data.get('target') or '').strip()
    if not target:
        return jsonify({'error': f'Enter a valid {kind} first.'}), 400

    code = f"{random.randint(100000, 999999)}"
    session[f'reg_{kind}_code'] = code
    session[f'reg_{kind}_target'] = target.lower()

    if kind == 'email':
        brevo_key = (
            os.environ.get('BREVO_API_KEY')
            or os.environ.get('BREVO_KEY')
            or os.environ.get('SENDINBLUE_API_KEY')
            or ''
        ).strip()
        sender_email = (
            os.environ.get('BREVO_SENDER')
            or os.environ.get('MAIL_USERNAME')
            or os.environ.get('EMAIL_USER')
            or os.environ.get('OFFICIAL_ADMIN_EMAIL')
            or ''
        ).strip()

        if brevo_key:
            try:
                import json as _json
                import urllib.error
                if not sender_email:
                    return jsonify({'error': 'Set BREVO_SENDER in Render Environment to your verified Brevo email.'}), 500

                payload = _json.dumps({
                    'sender': {'name': 'SA Feed', 'email': sender_email},
                    'to': [{'email': target}],
                    'subject': f'SA Feed Verification Code: {code}',
                    'textContent': f'Your SA Feed verification code is: {code}'
                }).encode('utf-8')

                brevo_host = "api." + "brevo.com"
                brevo_path = "/v3/" + "smtp/email"
                brevo_url = "https://" + brevo_host + brevo_path

                req = urllib.request.Request(
                    brevo_url,
                    data=payload,
                    headers={
                        'api-key': brevo_key,
                        'Content-Type': 'application/json',
                        'Accept': 'application/json',
                        'User-Agent': 'SAFeed/1.0'
                    },
                    method='POST'
                )
                with urllib.request.urlopen(req, timeout=12) as resp:
                    status_code = getattr(resp, 'status', 201)
                    raw_body = resp.read().decode('utf-8', errors='ignore').strip()

                if status_code in (200, 201, 202):
                    if raw_body.startswith('{'):
                        data_out = _json.loads(raw_body)
                        if data_out.get('messageId'):
                            return jsonify({'status': 'sent', 'msg': 'Code sent! Check your Gmail inbox or Spam folder.'})
                    elif not raw_body:
                        return jsonify({'status': 'sent', 'msg': 'Code sent! Check your Gmail inbox or Spam folder.'})

                return jsonify({'error': f'Unexpected Brevo response ({status_code}): {raw_body[:120]}'}), 500
            except urllib.error.HTTPError as he:
                raw = he.read().decode('utf-8', errors='ignore')
                try:
                    msg = _json.loads(raw).get('message') or raw
                except Exception:
                    msg = raw
                return jsonify({'error': f'Brevo ({he.code}): {msg[:180]}'}), 500
            except Exception as e:
                return jsonify({'error': f'Email failed: {e}'}), 500


        return jsonify({'status': 'sent', 'msg': f'Demo email code: {code}'})

    if kind == 'phone':
        at_key = (os.environ.get('AFRICASTALKING_API_KEY') or os.environ.get('AT_API_KEY') or '').strip()
        at_user = (
            os.environ.get('AFRICASTALKING_USERNAME')
            or os.environ.get('AT_USERNAME')
            or os.environ.get('AFRICASTALKING_USER')
            or 'sandbox'
        ).strip()
        if at_key:
            try:
                at_host = ('api.sandbox.' if at_user == 'sandbox' else 'api.') + 'africastalking.com'
                sms_url = 'https://' + at_host + '/version1/messaging'
                body = urllib.parse.urlencode({
                    'username': at_user,
                    'to': target,
                    'message': f'SA Feed SMS Code: {code}'
                }).encode('utf-8')
                req = urllib.request.Request(
                    sms_url,
                    data=body,
                    headers={
                        'apiKey': at_key,
                        'Accept': 'application/json',
                        'Content-Type': 'application/x-www-form-urlencoded'
                    }
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    resp.read()
                return jsonify({'status': 'sent', 'msg': 'SMS code sent to your phone!'})
            except Exception:
                return jsonify({'status': 'sent', 'msg': f'Your phone verification code is: {code}'})

        return jsonify({'status': 'sent', 'msg': f'Your phone verification code is: {code}'})

    return jsonify({'error': 'Invalid type'}), 400

@app.route('/api/register/complete', methods=['POST'])
def api_register_complete():
    from flask import session
    from werkzeug.security import generate_password_hash

    _ensure_reg_extra_cols()
    d = request.get_json(silent=True) or {}
    username = (d.get('username') or '').strip()
    password = (d.get('password') or '').strip()
    first_name = (d.get('first_name') or '').strip()
    last_name = (d.get('last_name') or '').strip()
    birthdate = (d.get('birthdate') or '').strip()
    email = (d.get('email') or '').strip().lower()
    phone = (d.get('phone') or '').strip()
    email_code = (d.get('email_code') or '').strip()
    phone_code = (d.get('phone_code') or '').strip()

    if not all([username, password, first_name, last_name, birthdate, email, phone]):
        return jsonify({'error': 'Please fill in all fields.'}), 400
    if email_code != session.get('reg_email_code') or email != session.get('reg_email_target'):
        return jsonify({'error': 'Invalid email verification code.'}), 400
    if phone_code != session.get('reg_phone_code') or phone.lower() != session.get('reg_phone_target'):
        return jsonify({'error': 'Invalid phone SMS verification code.'}), 400
    if User.query.filter((db.func.lower(User.username) == username.lower()) | (db.func.lower(User.email) == email)).first():
        return jsonify({'error': 'Username or email is already registered.'}), 400

    is_first_user = (User.query.count() == 0)
    admin_em = (os.environ.get('OFFICIAL_ADMIN_EMAIL') or '').strip().lower()

    u = User(username=username, email=email, password_hash=generate_password_hash(password), avatar_url='/static/icon-192.png')
    if hasattr(u, 'is_admin'):
        u.is_admin = bool(is_first_user or (admin_em and email == admin_em))
    if hasattr(u, 'phone'): u.phone = phone
    if hasattr(u, 'phone_number'): u.phone_number = phone
    if hasattr(u, 'email_verified'): u.email_verified = True
    db.session.add(u)
    db.session.commit()


    db.session.execute(
        db.text("UPDATE users SET first_name=:fn, last_name=:ln, birthdate=:bd, phone_verified=:pv WHERE id=:id"),
        {'fn': first_name, 'ln': last_name, 'bd': birthdate, 'pv': True, 'id': u.id}
    )
    db.session.commit()
    login_user(u, remember=True)
    return jsonify({'status': 'ok', 'redirect': url_for('feed')})

with app.app_context():
    _ensure_reg_extra_cols()
    try:
        if not User.query.filter_by(is_admin=True).first():
            first_u = User.query.order_by(User.id.asc()).first()
            if first_u:
                first_u.is_admin = True
                db.session.commit()
    except Exception:
        db.session.rollback()


@app.route('/api/register/check', methods=['POST'])
def api_register_check():
    d = request.get_json(silent=True) or {}
    field = (d.get('field') or '').strip()
    val = (d.get('value') or '').strip()
    if not val:
        return jsonify({'available': False, 'error': ''})

    if field == 'username':
        exists = User.query.filter(db.func.lower(User.username) == val.lower()).first()
        return jsonify({'available': not bool(exists), 'error': 'Username is already taken.' if exists else ''})

    if field == 'email':
        if '@' not in val or '.' not in val.split('@')[-1]:
            return jsonify({'available': False, 'error': 'Enter a valid email address.'})
        exists = User.query.filter(db.func.lower(User.email) == val.lower()).first()
        return jsonify({'available': not bool(exists), 'error': 'Email is already registered.' if exists else ''})

    if field == 'phone':
        digits = ''.join(ch for ch in val if ch.isdigit())
        if len(digits) < 9:
            return jsonify({'available': False, 'error': 'Enter a valid phone number.'})
        tail = digits[-9:]
        exists = False
        for col in ('phone', 'phone_number'):
            if hasattr(User, col):
                hit = User.query.filter(getattr(User, col).like(f'%{tail}')).first()
                if hit:
                    exists = True
                    break
        return jsonify({'available': not bool(exists), 'error': 'Phone number is already registered.' if exists else ''})

    return jsonify({'available': False, 'error': 'Invalid field'})

@app.route('/api/register/verify-code', methods=['POST'])
def api_register_verify_code():
    from flask import session
    d = request.get_json(silent=True) or {}
    raw_kind = (d.get('kind') or '').strip().lower()
    kind = 'phone' if raw_kind in ('phone', 'sms', 'whatsapp') else raw_kind
    target = (d.get('target') or '').strip().lower()
    code = ''.join(ch for ch in str(d.get('code') or '') if ch.isdigit())

    saved_code = str(session.get(f'reg_{kind}_code') or '').strip()
    saved_target = str(session.get(f'reg_{kind}_target') or '').strip().lower()

    if not saved_code:
        return jsonify({'valid': False, 'error': 'Code expired. Tap Resend for a fresh 6-digit code.'})
    if code == saved_code and target == saved_target:
        session[f'reg_{kind}_verified'] = True
        session.modified = True
        return jsonify({'valid': True})
    return jsonify({'valid': False, 'error': 'Incorrect 6-digit code. Please check and try again.'})


@app.route('/api/settings/check-contact', methods=['POST'])
@login_required
def api_settings_check_contact():
    d = request.get_json(silent=True) or {}
    field = (d.get('field') or '').strip()
    val = (d.get('value') or '').strip()

    if field == 'email':
        if '@' not in val or '.' not in val.split('@')[-1]:
            return jsonify({'available': False, 'error': 'Enter a valid email address.'})
        exists = User.query.filter(User.id != current_user.id, db.func.lower(User.email) == val.lower()).first()
        return jsonify({'available': not bool(exists), 'error': 'Email is already used by another account.' if exists else ''})

    if field == 'phone':
        digits = ''.join(ch for ch in val if ch.isdigit())
        if len(digits) < 9:
            return jsonify({'available': False, 'error': 'Enter a valid phone number.'})
        tail = digits[-9:]
        for col in ('phone', 'phone_number'):
            if hasattr(User, col):
                hit = User.query.filter(User.id != current_user.id, getattr(User, col).like(f'%{tail}')).first()
                if hit:
                    return jsonify({'available': False, 'error': 'Phone number is already used by another account.'})
        return jsonify({'available': True, 'error': ''})

    return jsonify({'available': False, 'error': 'Invalid field'})

@app.route('/api/settings/save-contact', methods=['POST'])
@login_required
def api_settings_save_contact():
    from flask import session
    _ensure_reg_extra_cols()
    d = request.get_json(silent=True) or {}
    new_email = (d.get('email') or '').strip().lower()
    new_phone = (d.get('phone') or '').strip()
    channel = (d.get('channel') or '').strip().lower()

    known_emails = {
        (getattr(current_user, 'email', '') or '').strip().lower(),
        (getattr(current_user, 'contact_email', '') or '').strip().lower()
    } - {''}
    cur_phone = (getattr(current_user, 'phone', '') or getattr(current_user, 'phone_number', '') or '').strip()

    if channel == 'email':
        if not session.get('reg_email_verified') or session.get('reg_email_target') != new_email:
            return jsonify({'error': 'Please enter the 6-digit code sent to your email first.'}), 400
    elif channel in ('phone', 'sms', 'whatsapp'):
        if not session.get('reg_phone_verified') or session.get('reg_phone_target') != new_phone.lower():
            return jsonify({'error': 'Please enter the 6-digit phone verification code first.'}), 400

    if new_email and new_email not in known_emails:
        if channel == 'email' or not known_emails:
            current_user.email = new_email
            if hasattr(current_user, 'contact_email'):
                current_user.contact_email = new_email
            if hasattr(current_user, 'email_verified'):
                current_user.email_verified = True

    if new_phone and new_phone != cur_phone:
        if hasattr(current_user, 'phone'):
            current_user.phone = new_phone
        if hasattr(current_user, 'phone_number'):
            current_user.phone_number = new_phone
        db.session.commit()
        try:
            db.session.execute(db.text("UPDATE users SET phone_verified = :pv WHERE id = :id"), {'pv': True, 'id': current_user.id})
            db.session.commit()
        except Exception:
            db.session.rollback()


    db.session.commit()
    session.pop('reg_email_verified', None)
    session.pop('reg_phone_verified', None)
    return jsonify({'status': 'ok', 'msg': 'Verified Contact Details saved!'})


# def _ensure_ads_tables():
#     stmts = [
#         """CREATE TABLE IF NOT EXISTS ministry_profiles (
#             id SERIAL PRIMARY KEY,
#             user_id INTEGER NOT NULL,
#             ministry_name VARCHAR(150) NOT NULL,
#             categories TEXT DEFAULT '',
#             location VARCHAR(150) DEFAULT '',
#             branches INTEGER DEFAULT 1,
#             email VARCHAR(150) DEFAULT '',
#             phone VARCHAR(50) DEFAULT '',
#             description TEXT DEFAULT '',
#             badge_applied BOOLEAN DEFAULT FALSE,
#             verified_badge BOOLEAN DEFAULT FALSE,
#             created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
#         )""",
#         """CREATE TABLE IF NOT EXISTS ministry_ads (
#             id SERIAL PRIMARY KEY,
#             ministry_id INTEGER NOT NULL,
#             user_id INTEGER NOT NULL,
#             ad_kind VARCHAR(80) DEFAULT 'Crusade Banner',
#             title VARCHAR(160) NOT NULL,
#             caption TEXT DEFAULT '',
#             banner_url TEXT DEFAULT '',
#             external_url TEXT DEFAULT '',
#             tier VARCHAR(30) DEFAULT 'community',
#             days_total INTEGER DEFAULT 5,
#             amount_usd INTEGER DEFAULT 150,
#             payment_method VARCHAR(40) DEFAULT 'Airtel Money',
#             payment_ref VARCHAR(120) DEFAULT '',
#             status VARCHAR(30) DEFAULT 'active',
#             reminders_sent INTEGER DEFAULT 0,
#             created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
#             expires_at TIMESTAMP NOT NULL
#         )"""
#     ]
#     for s in stmts:
#         try:
#             db.session.execute(db.text(s))
#             db.session.commit()
#         except Exception:
#             db.session.rollback()

# def _is_safe_gospel_url(url):
#     u = (url or '').strip().lower()
#     if not u:
#         return True
#     if not (u.startswith('https://') or u.startswith('http://')):
#         return False
#     blocked = ('porn', 'xxx', 'sex', 'nude', 'escort', 'casino', 'betting', '1xbet', 'onlyfans', 'xnxx', 'xvideos', 'gamble', 'adult')
#     return not any(w in u for w in blocked)

# def _send_brevo_notice(to_email, subject, body_text):
#     import json as _json, urllib.request
#     brevo_key = (os.environ.get('BREVO_API_KEY') or os.environ.get('BREVO_KEY') or '').strip()
#     sender = (os.environ.get('BREVO_SENDER') or os.environ.get('MAIL_USERNAME') or '').strip()
#     if not (brevo_key and sender and to_email):
#         return False
#     try:
#         payload = _json.dumps({
#             'sender': {'name': 'SA Feed Kingdom Ads', 'email': sender},
#             'to': [{'email': to_email}],
#             'subject': subject,
#             'textContent': body_text
#         }).encode('utf-8')
#         req = urllib.request.Request(
#             'https://brevo.com', data=payload,
#             headers={'api-key': brevo_key, 'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'SAFeed/1.0'}
#         )
#         with urllib.request.urlopen(req, timeout=10) as resp:
#             resp.read()
#         return True
#     except Exception:
#         return False

# def _process_ad_5day_reminders():
#     import datetime
#     try:
#         _ensure_ads_tables()
#         now = datetime.datetime.utcnow()
#         rows = db.session.execute(db.text("""
#             SELECT a.id, a.title, a.days_total, a.reminders_sent, a.created_at, a.expires_at, m.email, m.ministry_name
#             FROM ministry_ads a JOIN ministry_profiles m ON a.ministry_id = m.id
#             WHERE a.status = 'active'
#         """)).fetchall()
#         domain = os.environ.get('PUBLIC_APP_DOMAIN', 'safeed.bncryptospace.workers.dev').strip()
#         for r in rows:
#             ad_id, title, days_tot, sent_cnt, c_at, exp_at, em, m_name = r
#             elapsed_days = max(0, (now - c_at).days)
#             due_count = elapsed_days // 5
#             if due_count > sent_cnt and due_count >= 1:
#                 rem_days = max(0, (exp_at - now).days)
#                 if rem_days == 0 or now >= exp_at:
#                     status_line = f'Your ad "{title}" finishes today! Would you like to extend it?'
#                 else:
#                     status_line = f'{rem_days} days remaining on your ad "{title}". Would you like to extend?'
#                 body = (
#                     f"Hello {m_name},\n\n{status_line}\n"
#                     f"Extend for 10, 15, 20, 30, 60, 90, 120, or 365 days (or custom days at $30/day) here:\n"
#                     f"https://{domain}/ads?extend={ad_id}\n\nGod bless your ministry,\nSA Feed Team"
#                 )
#                 _send_brevo_notice(em, f"SA Feed Ad Update: {title}", body)
#                 new_status = 'expired' if now >= exp_at else 'active'
#                 db.session.execute(db.text("UPDATE ministry_ads SET reminders_sent=:rc, status=:st WHERE id=:id"), {'rc': due_count, 'st': new_status, 'id': ad_id})
#                 db.session.commit()
#     except Exception:
#         db.session.rollback()


# @app.route('/ads')
# @login_required
# def ministry_ads_page():
#     _ensure_ads_tables()
#     _process_ad_5day_reminders()
#     prof = db.session.execute(db.text("SELECT * FROM ministry_profiles WHERE user_id=:u ORDER BY id DESC LIMIT 1"), {'u': current_user.id}).mappings().first()
#     ads = db.session.execute(db.text("SELECT * FROM ministry_ads WHERE user_id=:u ORDER BY created_at DESC"), {'u': current_user.id}).mappings().all()
#     return render_template('ads.html', profile=prof, my_ads=ads)

# @app.route('/api/ads/check-ministry-contact', methods=['POST'])
# @login_required
# def api_ads_check_contact():
#     _ensure_ads_tables()
#     d = request.get_json(silent=True) or {}
#     field = (d.get('field') or '').strip()
#     val = (d.get('value') or '').strip()
#     if field == 'email':
#         u_hit = User.query.filter(User.id != current_user.id, db.func.lower(User.email) == val.lower()).first()
#         m_hit = db.session.execute(db.text("SELECT id FROM ministry_profiles WHERE user_id != :u AND LOWER(email)=:e"), {'u': current_user.id, 'e': val.lower()}).first()
#         taken = bool(u_hit or m_hit)
#         return jsonify({'available': not taken, 'error': 'Email is already registered to another user/ministry.' if taken else ''})
#     if field == 'phone':
#         tail = ''.join(c for c in val if c.isdigit())[-9:]
#         if len(tail) < 9:
#             return jsonify({'available': False, 'error': 'Enter a valid phone number.'})
#         u_hit = User.query.filter(User.id != current_user.id, User.phone.like(f'%{tail}')).first() if hasattr(User, 'phone') else None
#         m_hit = db.session.execute(db.text("SELECT id FROM ministry_profiles WHERE user_id != :u AND phone LIKE :p"), {'u': current_user.id, 'p': f'%{tail}'}).first()
#         taken = bool(u_hit or m_hit)
#         return jsonify({'available': not taken, 'error': 'Phone number is already registered to another user/ministry.' if taken else ''})
#     return jsonify({'available': False})

# @app.route('/api/ads/register-ministry', methods=['POST'])
# @login_required
# def api_ads_register_ministry():
#     from flask import session
#     _ensure_ads_tables()
#     d = request.get_json(silent=True) or {}
#     m_name = (d.get('ministry_name') or '').strip()
#     cats = ', '.join(d.get('categories') or [])
#     loc = (d.get('location') or '').strip()
#     branches = max(1, int(d.get('branches') or 1))
#     email = (d.get('email') or '').strip().lower()
#     phone = (d.get('phone') or '').strip()
#     desc = (d.get('description') or '').strip()
#     badge_app = bool(d.get('badge_applied'))

#     if not all([m_name, loc, email, phone]):
#         return jsonify({'error': 'Please fill in Ministry Name, Location, Email, and Phone.'}), 400
#     if not session.get('reg_email_verified') or session.get('reg_email_target') != email:
#         return jsonify({'error': 'Please verify your Ministry Email code first.'}), 400
#     if not session.get('reg_phone_verified') or session.get('reg_phone_target') != phone.lower():
#         return jsonify({'error': 'Please verify your Ministry Phone code first.'}), 400

#     existing = db.session.execute(db.text("SELECT id FROM ministry_profiles WHERE user_id=:u"), {'u': current_user.id}).first()
#     if existing:
#         db.session.execute(db.text("""
#             UPDATE ministry_profiles SET ministry_name=:mn, categories=:ct, location=:lc, branches=:br,
#             email=:em, phone=:ph, description=:ds, badge_applied=:ba WHERE id=:id
#         """), {'mn': m_name, 'ct': cats, 'lc': loc, 'br': branches, 'em': email, 'ph': phone, 'ds': desc, 'ba': badge_app, 'id': existing[0]})
#         mid = existing[0]
#     else:
#         mid = db.session.execute(db.text("""
#             INSERT INTO ministry_profiles (user_id, ministry_name, categories, location, branches, email, phone, description, badge_applied)
#             VALUES (:u, :mn, :ct, :lc, :br, :em, :ph, :ds, :ba) RETURNING id
#         """), {'u': current_user.id, 'mn': m_name, 'ct': cats, 'lc': loc, 'br': branches, 'em': email, 'ph': phone, 'ds': desc, 'ba': badge_app}).scalar()
#     db.session.commit()
#     return jsonify({'status': 'ok', 'ministry_id': mid})

# @app.route('/api/ads/create', methods=['POST'])
# @login_required
# def api_ads_create():
#     import datetime, uuid
#     from werkzeug.utils import secure_filename
#     _ensure_ads_tables()
#     prof = db.session.execute(db.text("SELECT id, ministry_name, email FROM ministry_profiles WHERE user_id=:u ORDER BY id DESC LIMIT 1"), {'u': current_user.id}).first()
#     if not prof:
#         return jsonify({'error': 'Register your ministry profile first.'}), 400

#     ad_kind = (request.form.get('ad_kind') or 'Crusade Banner').strip()
#     title = (request.form.get('title') or '').strip()
#     caption = (request.form.get('caption') or '').strip()
#     ext_url = (request.form.get('external_url') or '').strip()
#     tier = (request.form.get('tier') or 'community').strip().lower()
#     days = max(1, int(request.form.get('days') or 5))
#     pay_method = (request.form.get('payment_method') or 'Airtel Money').strip()
#     pay_ref = (request.form.get('payment_ref') or '').strip()

#     if not title:
#         return jsonify({'error': 'Enter an Ad or Crusade title.'}), 400
#     if not _is_safe_gospel_url(ext_url):
#         return jsonify({'error': 'External link must be a clean http/https URL (no spam or adult links).'}), 400

#     banner_url = ''
#     f = request.files.get('banner')
#     if f and f.filename:
#         ext = os.path.splitext(secure_filename(f.filename))[1].lower()
#         if os.environ.get('CLOUDINARY_URL') or os.environ.get('CLOUDINARY_API_KEY'):
#             import cloudinary.uploader
#             up = cloudinary.uploader.upload(f, resource_type='image', folder='sa_feed_ads')
#             banner_url = up.get('secure_url') or up.get('url') or ''
#         else:
#             up_dir = os.path.join(app.root_path, 'static', 'uploads')
#             os.makedirs(up_dir, exist_ok=True)
#             fn = f"ad_{uuid.uuid4().hex[:10]}{ext}"
#             f.save(os.path.join(up_dir, fn))
#             banner_url = f"/static/uploads/{fn}"

#     amount_usd = days * 30
#     now = datetime.datetime.utcnow()
#     exp = now + datetime.timedelta(days=days)
#     ad_id = db.session.execute(db.text("""
#         INSERT INTO ministry_ads (ministry_id, user_id, ad_kind, title, caption, banner_url, external_url, tier, days_total, amount_usd, payment_method, payment_ref, created_at, expires_at)
#         VALUES (:mid, :uid, :ak, :tt, :cp, :bu, :eu, :tr, :dy, :am, :pm, :pr, :ca, :ea) RETURNING id
#     """), {'mid': prof[0], 'uid': current_user.id, 'ak': ad_kind, 'tt': title, 'cp': caption, 'bu': banner_url, 'eu': ext_url, 'tr': tier, 'dy': days, 'am': amount_usd, 'pm': pay_method, 'pr': pay_ref, 'ca': now, 'ea': exp}).scalar()
#     db.session.commit()

#     domain = os.environ.get('PUBLIC_APP_DOMAIN', 'safeed.bncryptospace.workers.dev').strip()
#     _send_brevo_notice(
#         prof[2],
#         f"Ad Created: {title} ({days} Days)",
#         f"Hello {prof[1]},\n\nYour {tier.upper()} ad \"{title}\" ({ad_kind}) is now live for {days} days (${amount_usd} USD via {pay_method}).\n"
#         f"We will remind you every 5 days. Manage or extend anytime at: https://{domain}/ads?extend={ad_id}"
#     )
#     return jsonify({'status': 'ok', 'ad_id': ad_id})

# @app.route('/api/ads/extend', methods=['POST'])
# @login_required
# def api_ads_extend():
#     import datetime
#     _ensure_ads_tables()
#     d = request.get_json(silent=True) or {}
#     ad_id = int(d.get('ad_id') or 0)
#     add_days = max(1, int(d.get('days') or 10))
#     pay_method = (d.get('payment_method') or 'Airtel Money').strip()
#     pay_ref = (d.get('payment_ref') or '').strip()

#     ad = db.session.execute(db.text("SELECT id, title, days_total, amount_usd, expires_at FROM ministry_ads WHERE id=:id AND user_id=:u"), {'id': ad_id, 'u': current_user.id}).first()
#     if not ad:
#         return jsonify({'error': 'Ad not found.'}), 404

#     now = datetime.datetime.utcnow()
#     base_exp = ad[4] if ad[4] and ad[4] > now else now
#     new_exp = base_exp + datetime.timedelta(days=add_days)
#     add_usd = add_days * 30
#     new_days = (ad[2] or 0) + add_days
#     new_usd = (ad[3] or 0) + add_usd

#     db.session.execute(db.text("""
#         UPDATE ministry_ads SET days_total=:dt, amount_usd=:am, expires_at=:ex, status='active', payment_method=:pm, payment_ref=:pr WHERE id=:id
#     """), {'dt': new_days, 'am': new_usd, 'ex': new_exp, 'pm': pay_method, 'pr': pay_ref, 'id': ad_id})
#     db.session.commit()

#     prof = db.session.execute(db.text("SELECT ministry_name, email FROM ministry_profiles WHERE user_id=:u LIMIT 1"), {'u': current_user.id}).first()
#     if prof:
#         _send_brevo_notice(prof[1], f"Ad Extended: {ad[1]} (+{add_days} Days)", f"Hello {prof[0]},\n\nYour ad \"{ad[1]}\" was extended by {add_days} days (${add_usd} USD). New total: {new_days} days.")
#     return jsonify({'status': 'ok', 'new_days': new_days, 'added_usd': add_usd})

# @app.route('/api/ads/active-feed')
# def api_ads_active_feed():
#     import datetime
#     _ensure_ads_tables()
#     _process_ad_5day_reminders()
#     now = datetime.datetime.utcnow()
#     rows = db.session.execute(db.text("""
#         SELECT a.id, a.ad_kind, a.title, a.caption, a.banner_url, a.external_url, a.tier, a.created_at,
#                m.ministry_name, m.location, m.branches, m.verified_badge, m.categories
#         FROM ministry_ads a JOIN ministry_profiles m ON a.ministry_id = m.id
#         WHERE a.status = 'active' AND a.expires_at > :now
#         ORDER BY CASE LOWER(a.tier) WHEN 'premium' THEN 1 WHEN 'local' THEN 2 ELSE 3 END ASC, a.created_at DESC
#         LIMIT 12
#     """), {'now': now}).mappings().all()
#     return jsonify([dict(r) for r in rows])


def _ensure_ads_tables():
    stmts = [
        """CREATE TABLE IF NOT EXISTS ministry_profiles (
            id SERIAL PRIMARY KEY, user_id INTEGER UNIQUE NOT NULL, name VARCHAR(160) NOT NULL,
            tags TEXT DEFAULT '', location VARCHAR(140) DEFAULT '', branches INTEGER DEFAULT 1,
            description TEXT DEFAULT '', apply_badge BOOLEAN DEFAULT FALSE,
            email VARCHAR(160) DEFAULT '', phone VARCHAR(60) DEFAULT '', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS gospel_ads (
            id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, ministry_name VARCHAR(160) DEFAULT '',
            title VARCHAR(200) NOT NULL, ad_type VARCHAR(80) DEFAULT 'Crusade Banner', tier VARCHAR(40) DEFAULT 'premium',
            banner_url TEXT DEFAULT '', external_link TEXT DEFAULT '', total_days INTEGER DEFAULT 30,
            amount_usd INTEGER DEFAULT 900, payment_method VARCHAR(40) DEFAULT 'airtel',
            payment_ref VARCHAR(120) DEFAULT '', status VARCHAR(30) DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, expires_at TIMESTAMP NOT NULL,
            last_reminder_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
        """CREATE TABLE IF NOT EXISTS used_tx_refs (
            tx_ref VARCHAR(140) PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )"""
    ]
    for s in stmts:
        try:
            db.session.execute(db.text(s))
            db.session.commit()
        except Exception:
            db.session.rollback()

def _claim_unique_tx_ref(tx_ref, user_id):
    clean = (tx_ref or '').strip().upper()
    if len(clean) < 4:
        return False, 'Enter a valid Transaction ID (at least 4 characters).'
    exists = db.session.execute(db.text("SELECT tx_ref FROM used_tx_refs WHERE tx_ref = :tx"), {'tx': clean}).first()
    if exists:
        return False, 'Duplicate Transaction ID: this payment receipt has already been used.'
    db.session.execute(db.text("INSERT INTO used_tx_refs (tx_ref, user_id) VALUES (:tx, :uid)"), {'tx': clean, 'uid': user_id})
    return True, clean

def _send_ad_brevo_email(to_email, subject, body_text):
    import json as _json, urllib.error, urllib.request
    brevo_key = (os.environ.get('BREVO_API_KEY') or os.environ.get('BREVO_KEY') or '').strip()
    sender = (os.environ.get('BREVO_SENDER') or os.environ.get('MAIL_USERNAME') or os.environ.get('OFFICIAL_ADMIN_EMAIL') or '').strip()
    if not brevo_key:
        return False, 'BREVO_API_KEY is missing in Render Environment.'
    if not sender:
        return False, 'BREVO_SENDER is missing in Render Environment.'
    if not to_email:
        return False, 'No ministry email address on file.'
    try:
        payload = _json.dumps({
            'sender': {'name': 'SA Feed Ministry Ads', 'email': sender},
            'to': [{'email': to_email}],
            'subject': subject,
            'textContent': body_text
        }).encode('utf-8')
        api_host = ".".join(["api", "brevo", "com"])
        api_path = "/".join(["", "v3", "smtp", "email"])
        brevo_api_url = f"https://{api_host}{api_path}"

        req = urllib.request.Request(
            brevo_api_url,
            data=payload,
            headers={
                'api-key': brevo_key,
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                'User-Agent': 'SAFeed/1.0'
            }
        )




        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read().decode('utf-8', errors='ignore')
        if '<html' in raw.lower():
            return False, 'Brevo returned HTML instead of API JSON.'
        return True, f'Receipt sent to {to_email}'
    except urllib.error.HTTPError as he:
        raw = he.read().decode('utf-8', errors='ignore')
        try:
            msg = _json.loads(raw).get('message') or raw
        except Exception:
            msg = raw
        return False, f'Brevo ({he.code}): {msg[:140]}'
    except Exception as e:
        return False, f'Email error: {e}'


@app.route('/api/ads/register-ministry', methods=['POST'])
@login_required
def api_ads_register_ministry():
    from flask import session
    _ensure_ads_tables()
    d = request.get_json(silent=True) or {}
    name = (d.get('name') or '').strip()
    tags = ', '.join(d.get('tags') or [])
    loc = (d.get('location') or '').strip()
    branches = max(1, int(d.get('branches') or 1))
    desc = (d.get('description') or '').strip()
    apply_badge = bool(d.get('apply_badge'))
    email = (d.get('email') or '').strip().lower()
    phone = (d.get('phone') or '').strip()

    if not name or not tags:
        return jsonify({'error': 'Ministry name and at least one category tile are required.'}), 400
    if not session.get('reg_email_verified') or session.get('reg_email_target') != email:
        return jsonify({'error': 'Please verify your ministry email code first.'}), 400
    if not session.get('reg_phone_verified') or session.get('reg_phone_target') != phone.lower():
        return jsonify({'error': 'Please verify your ministry phone code first.'}), 400

    exists = db.session.execute(db.text("SELECT id FROM ministry_profiles WHERE user_id = :uid"), {'uid': current_user.id}).first()
    if exists:
        db.session.execute(
            db.text("""UPDATE ministry_profiles SET name=:n, tags=:t, location=:l, branches=:b, description=:d,
                       apply_badge=:ab, email=:em, phone=:ph WHERE user_id=:uid"""),
            {'n': name, 't': tags, 'l': loc, 'b': branches, 'd': desc, 'ab': apply_badge, 'em': email, 'ph': phone, 'uid': current_user.id}
        )
    else:
        db.session.execute(
            db.text("""INSERT INTO ministry_profiles (user_id, name, tags, location, branches, description, apply_badge, email, phone)
                       VALUES (:uid, :n, :t, :l, :b, :d, :ab, :em, :ph)"""),
            {'uid': current_user.id, 'n': name, 't': tags, 'l': loc, 'b': branches, 'd': desc, 'ab': apply_badge, 'em': email, 'ph': phone}
        )
    db.session.commit()
    return jsonify({'status': 'ok'})

@app.route('/ads')
@login_required
def ads_hub():
    import datetime
    _ensure_ads_tables()
    min_row = db.session.execute(
        db.text("SELECT id, name, tags, location, branches, description, apply_badge, email, phone FROM ministry_profiles WHERE user_id = :uid"),
        {'uid': current_user.id}
    ).mappings().first()

    now = datetime.datetime.utcnow()
    ad_rows = db.session.execute(
        db.text("SELECT id, title, tier, status, payment_method, payment_ref, amount_usd, total_days, expires_at FROM gospel_ads WHERE user_id = :uid ORDER BY created_at DESC"),
        {'uid': current_user.id}
    ).mappings().all()

    my_ads = []
    for r in ad_rows:
        left = max(0, (r['expires_at'] - now).days) if r['expires_at'] else 0
        my_ads.append({**dict(r), 'days_left': left})

    pending_ads = []
    all_ads = []
    if getattr(current_user, 'is_admin', False):
        p_rows = db.session.execute(
            db.text("""SELECT g.id, g.ministry_name, g.title, g.tier, g.total_days, g.amount_usd,
                       g.payment_method, g.payment_ref, COALESCE(m.apply_badge, FALSE) AS has_badge
                       FROM gospel_ads g
                       LEFT JOIN ministry_profiles m ON g.user_id = m.user_id
                       WHERE g.status = 'pending' ORDER BY g.created_at ASC""")
        ).mappings().all()
        pending_ads = [dict(p) for p in p_rows]

        every_row = db.session.execute(
            db.text("""SELECT g.id, g.ministry_name, g.title, g.tier, g.status, g.total_days,
                       g.expires_at, COALESCE(m.apply_badge, FALSE) AS has_badge
                       FROM gospel_ads g
                       LEFT JOIN ministry_profiles m ON g.user_id = m.user_id
                       ORDER BY g.created_at DESC""")
        ).mappings().all()
        for r in every_row:
            left = max(0, (r['expires_at'] - now).days) if r['expires_at'] else 0
            all_ads.append({**dict(r), 'days_left': left})

    return render_template('ads.html', ministry=min_row, my_ads=my_ads, pending_ads=pending_ads, all_ads=all_ads)

@app.route('/api/ads/create', methods=['POST'])
@login_required
def api_ads_create():
    import datetime, re, uuid
    from werkzeug.utils import secure_filename
    _ensure_ads_tables()

    title = (request.form.get('title') or '').strip()
    ad_type = (request.form.get('ad_type') or 'Crusade Banner').strip()
    tier = (request.form.get('tier') or 'premium').strip().lower()
    days = max(1, int(request.form.get('days') or 30))
    pay_method = (request.form.get('payment_method') or 'airtel').strip()
    pay_ref = (request.form.get('payment_ref') or '').strip()
    ext_link = (request.form.get('external_link') or '').strip()

    if not title or not pay_ref:
        return jsonify({'error': 'Enter an ad headline and payment Transaction ID.'}), 400
    if ext_link and (not ext_link.startswith(('http://', 'https://')) or re.search(r'(porn|xxx|sex|nude|casino|bet|gambl|spam|malware)', ext_link, re.I)):
        return jsonify({'error': 'External link must be a valid HTTPS link free of spam or adult content.'}), 400

    ok_tx, tx_or_err = _claim_unique_tx_ref(pay_ref, current_user.id)
    if not ok_tx:
        return jsonify({'error': tx_or_err}), 400

    banner_url = ''
    f = request.files.get('banner')
    if f and f.filename:
        if os.environ.get('CLOUDINARY_URL') or os.environ.get('CLOUDINARY_API_KEY'):
            import cloudinary.uploader
            up = cloudinary.uploader.upload(f, resource_type='image', folder='sa_feed_ads')
            banner_url = up.get('secure_url') or up.get('url') or ''
        else:
            up_dir = os.path.join(app.root_path, 'static', 'uploads')
            os.makedirs(up_dir, exist_ok=True)
            fn = f"ad_{uuid.uuid4().hex[:10]}_{secure_filename(f.filename)}"
            f.save(os.path.join(up_dir, fn))
            banner_url = f"/static/uploads/{fn}"

    min_row = db.session.execute(db.text("SELECT name, email FROM ministry_profiles WHERE user_id = :uid"), {'uid': current_user.id}).mappings().first()
    min_name = min_row['name'] if min_row else current_user.username
    to_email = (min_row['email'] if min_row and min_row['email'] else current_user.email) or ''

    now = datetime.datetime.utcnow()
    expires = now + datetime.timedelta(days=days)
    amount_usd = days * 30

    db.session.execute(
        db.text("""INSERT INTO gospel_ads (user_id, ministry_name, title, ad_type, tier, banner_url, external_link,
                   total_days, amount_usd, payment_method, payment_ref, status, created_at, expires_at, last_reminder_at)
                   VALUES (:uid, :mn, :t, :at, :tr, :bu, :el, :td, :amt, :pm, :pr, 'pending', :ca, :ea, :lr)"""),
        {'uid': current_user.id, 'mn': min_name, 't': title, 'at': ad_type, 'tr': tier, 'bu': banner_url,
         'el': ext_link, 'td': days, 'amt': amount_usd, 'pm': pay_method, 'pr': tx_or_err, 'ca': now, 'ea': expires, 'lr': now}
    )
    db.session.commit()

    ads_url = f"https://{os.environ.get('PUBLIC_APP_DOMAIN', 'safeed.bncryptospace.workers.dev')}/ads"
    mail_ok, mail_msg = _send_ad_brevo_email(
        to_email,
        f"SA Feed Ad Receipt (Pending Approval): {title}",
        f"Blessings {min_name},\n\nWe received your {tier.title()} ad \"{title}\" ({days} days, ${amount_usd} USD).\n"
        f"Payment Method: {pay_method.upper()} | TxID: {tx_or_err}\n"
        f"Status: Pending Admin Payment Verification. Once verified, your ad goes live on the homepage.\nManage here: {ads_url}"
    )
    return jsonify({'status': 'ok', 'email_ok': mail_ok, 'email_msg': mail_msg})

@app.route('/api/ads/extend', methods=['POST'])
@login_required
def api_ads_extend():
    import datetime
    _ensure_ads_tables()
    d = request.get_json(silent=True) or {}
    ad_id = int(d.get('ad_id') or 0)
    add_days = max(1, int(d.get('days') or 10))
    pay_ref = (d.get('payment_ref') or '').strip()

    ok_tx, tx_or_err = _claim_unique_tx_ref(pay_ref, current_user.id)
    if not ok_tx:
        return jsonify({'error': tx_or_err}), 400

    ad = db.session.execute(db.text("SELECT id, title, total_days, amount_usd, expires_at FROM gospel_ads WHERE id=:id AND user_id=:uid"), {'id': ad_id, 'uid': current_user.id}).mappings().first()
    if not ad:
        return jsonify({'error': 'Ad not found.'}), 404

    now = datetime.datetime.utcnow()
    base_exp = ad['expires_at'] if (ad['expires_at'] and ad['expires_at'] > now) else now
    new_exp = base_exp + datetime.timedelta(days=add_days)
    new_total_days = int(ad['total_days'] or 0) + add_days
    new_total_usd = int(ad['amount_usd'] or 0) + (add_days * 30)

    db.session.execute(
        db.text("UPDATE gospel_ads SET total_days=:td, amount_usd=:amt, payment_ref=:pr, expires_at=:ea, status='pending' WHERE id=:id"),
        {'td': new_total_days, 'amt': new_total_usd, 'pr': tx_or_err, 'ea': new_exp, 'id': ad_id}
    )
    db.session.commit()

    min_row = db.session.execute(db.text("SELECT name, email FROM ministry_profiles WHERE user_id = :uid"), {'uid': current_user.id}).mappings().first()
    to_email = (min_row['email'] if min_row and min_row['email'] else current_user.email) or ''
    mail_ok, mail_msg = _send_ad_brevo_email(
        to_email,
        f"SA Feed Extension Receipt (+{add_days} Days): {ad['title']}",
        f"Extension of +{add_days} days (${add_days * 30} USD, TxID: {tx_or_err}) received for \"{ad['title']}\".\nStatus: Pending Admin Payment Verification."
    )
    return jsonify({'status': 'ok', 'email_ok': mail_ok, 'email_msg': mail_msg})

@app.route('/api/ads/approve', methods=['POST'])
@login_required
def api_ads_approve():
    import datetime
    if not getattr(current_user, 'is_admin', False):
        return jsonify({'error': 'Admin access required.'}), 403
    d = request.get_json(silent=True) or {}
    ad_id = int(d.get('ad_id') or 0)
    action = (d.get('action') or 'approve').strip()
    ad = db.session.execute(db.text("SELECT id, user_id, ministry_name, title, total_days FROM gospel_ads WHERE id=:id"), {'id': ad_id}).mappings().first()
    if not ad:
        return jsonify({'error': 'Ad not found.'}), 404

    now = datetime.datetime.utcnow()
    if action == 'approve':
        new_exp = now + datetime.timedelta(days=int(ad['total_days'] or 30))
        db.session.execute(db.text("UPDATE gospel_ads SET status='active', expires_at=:ea, last_reminder_at=:n WHERE id=:id"), {'ea': new_exp, 'n': now, 'id': ad_id})
        db.session.commit()
        m_row = db.session.execute(db.text("SELECT email FROM ministry_profiles WHERE user_id=:uid"), {'uid': ad['user_id']}).first()
        u_obj = db.session.get(User, ad['user_id'])
        to_em = (m_row[0] if m_row and m_row[0] else (u_obj.email if u_obj else '')) or ''
        _send_ad_brevo_email(to_em, f"Approved & Live: {ad['title']}", f"Blessings {ad['ministry_name']},\n\nYour payment was verified and \"{ad['title']}\" is now LIVE on SA Feed!")
        return jsonify({'status': 'ok', 'msg': 'Ad approved and published!'})
    else:
        db.session.execute(db.text("UPDATE gospel_ads SET status='rejected' WHERE id=:id"), {'id': ad_id})
        db.session.commit()
        m_row = db.session.execute(db.text("SELECT email FROM ministry_profiles WHERE user_id=:uid"), {'uid': ad['user_id']}).first()
        u_obj = db.session.get(User, ad['user_id'])
        to_em = (m_row[0] if m_row and m_row[0] else (u_obj.email if u_obj else '')) or ''
        ads_url = f"https://{os.environ.get('PUBLIC_APP_DOMAIN', 'safeed.bncryptospace.workers.dev')}/ads"
        _send_ad_brevo_email(to_em, f"Ad Rejected: {ad['title']}", f"Blessings {ad['ministry_name']},\n\nThe payment Transaction ID for \"{ad['title']}\" could not be verified and was rejected.\nSubmit a valid Transaction ID at: {ads_url}")
        return jsonify({'status': 'ok', 'msg': 'Ad rejected and user notified via email.'})

@app.route('/api/ads/delete', methods=['POST'])
@login_required
def api_ads_delete():
    if not getattr(current_user, 'is_admin', False):
        return jsonify({'error': 'Admin access required.'}), 403
    _ensure_ads_tables()
    d = request.get_json(silent=True) or {}
    ad_id = int(d.get('ad_id') or 0)
    db.session.execute(db.text("DELETE FROM gospel_ads WHERE id = :id"), {'id': ad_id})
    db.session.commit()
    return jsonify({'status': 'ok', 'msg': 'Ad deleted permanently.'})

@app.route('/api/ads/delete-ministry', methods=['POST'])
@login_required
def api_ads_delete_ministry():
    _ensure_ads_tables()
    db.session.execute(db.text("DELETE FROM gospel_ads WHERE user_id = :uid"), {'uid': current_user.id})
    db.session.execute(db.text("DELETE FROM ministry_profiles WHERE user_id = :uid"), {'uid': current_user.id})
    db.session.commit()
    return jsonify({'status': 'ok', 'msg': 'Ministry account deleted.'})

@app.route('/api/ads/resend-receipt', methods=['POST'])
@login_required
def api_ads_resend_receipt():
    _ensure_ads_tables()
    d = request.get_json(silent=True) or {}
    ad_id = int(d.get('ad_id') or 0)
    ad = db.session.execute(db.text("SELECT title, tier, total_days, amount_usd, payment_method, payment_ref, status FROM gospel_ads WHERE id=:id AND user_id=:uid"), {'id': ad_id, 'uid': current_user.id}).mappings().first()
    if not ad:
        return jsonify({'error': 'Ad not found.'}), 404
    min_row = db.session.execute(db.text("SELECT name, email FROM ministry_profiles WHERE user_id = :uid"), {'uid': current_user.id}).mappings().first()
    to_email = (min_row['email'] if min_row and min_row['email'] else current_user.email) or ''
    ok, msg = _send_ad_brevo_email(
        to_email,
        f"SA Feed Ad Receipt: {ad['title']}",
        f"Campaign: {ad['title']} ({ad['tier'].title()})\nDuration: {ad['total_days']} days | Amount: ${ad['amount_usd']} USD\n"
        f"Payment: {ad['payment_method'].upper()} | TxID: {ad['payment_ref']} | Status: {ad['status'].upper()}"
    )
    return jsonify({'ok': ok, 'msg': msg})


_last_ad_sweep = 0

def _process_5day_ad_reminders():
    global _last_ad_sweep
    import datetime, time
    if time.time() - _last_ad_sweep < 3600:  # Check once per hour
        return
    _last_ad_sweep = time.time()
    try:
        _ensure_ads_tables()
        now = datetime.datetime.utcnow()
        ads_url = f"https://{os.environ.get('PUBLIC_APP_DOMAIN', 'safeed.bncryptospace.workers.dev')}/ads"
        active_ads = db.session.execute(
            db.text("SELECT id, user_id, ministry_name, title, expires_at, last_reminder_at FROM gospel_ads WHERE status = 'active'")
        ).mappings().all()

        for ad in active_ads:
            exp = ad['expires_at']
            last_rem = ad['last_reminder_at'] or now
            if not exp:
                continue

            days_since_last = (now - last_rem).days
            days_left = max(0, (exp - now).days)

            # Trigger every 5 days OR when the ad finishes today
            if days_since_last >= 5 or days_left == 0:
                m_row = db.session.execute(db.text("SELECT email FROM ministry_profiles WHERE user_id=:uid"), {'uid': ad['user_id']}).first()
                u_obj = db.session.get(User, ad['user_id'])
                to_em = (m_row[0] if m_row and m_row[0] else (u_obj.email if u_obj else '')) or ''

                if days_left == 0:
                    subj = f"Action Needed: Your SA Feed Ad '{ad['title']}' Finishes Today"
                    msg = f"Blessings {ad['ministry_name']},\n\nYour ad \"{ad['title']}\" finishes today. Would you like to extend it (10, 15, 20, 30, 60, 90, 120, or 365 days at $30/day)?\nExtend here: {ads_url}"
                    db.session.execute(db.text("UPDATE gospel_ads SET status='expired', last_reminder_at=:n WHERE id=:id"), {'n': now, 'id': ad['id']})
                else:
                    subj = f"SA Feed Ad Update: {days_left} Days Remaining ({ad['title']})"
                    msg = f"Blessings {ad['ministry_name']},\n\nYour ad \"{ad['title']}\" has {days_left} days remaining. Would you like to extend your campaign days?\nExtend anytime here: {ads_url}"
                    db.session.execute(db.text("UPDATE gospel_ads SET last_reminder_at=:n WHERE id=:id"), {'n': now, 'id': ad['id']})

                db.session.commit()
                _send_ad_brevo_email(to_em, subj, msg)
    except Exception:
        db.session.rollback()

@app.before_request
def _run_ad_reminder_worker():
    _process_5day_ad_reminders()

def get_ranked_homepage_ads():
    import datetime
    try:
        _ensure_ads_tables()
        now = datetime.datetime.utcnow()
        rows = db.session.execute(
            db.text("""
                SELECT g.id, g.ministry_name, g.title, g.ad_type, g.tier, g.banner_url,
                       g.external_link, g.created_at, COALESCE(m.apply_badge, FALSE) AS has_badge
                FROM gospel_ads g
                LEFT JOIN ministry_profiles m ON g.user_id = m.user_id
                WHERE g.status = 'active' AND g.expires_at > :now
                ORDER BY CASE LOWER(g.tier) WHEN 'premium' THEN 1 WHEN 'local' THEN 2 ELSE 3 END ASC, g.created_at DESC
                LIMIT 10
            """),
            {'now': now}
        ).mappings().all()
        return [dict(r) for r in rows]
    except Exception:
        return []

def _ensure_badge_tables():
    for sql in [
        "ALTER TABLE users ADD COLUMN is_verified BOOLEAN DEFAULT FALSE",
        """CREATE TABLE IF NOT EXISTS badge_applications (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL,
            username VARCHAR(120) DEFAULT '',
            email VARCHAR(160) DEFAULT '',
            payment_method VARCHAR(40) DEFAULT 'airtel',
            tx_ref VARCHAR(140) NOT NULL,
            status VARCHAR(30) DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )"""
    ]:
        try:
            db.session.execute(db.text(sql))
            db.session.commit()
        except Exception:
            db.session.rollback()

@app.route('/api/badge/apply', methods=['POST'])
@login_required
def api_badge_apply():
    _ensure_ads_tables()
    _ensure_badge_tables()
    d = request.get_json(silent=True) or {}
    method = (d.get('payment_method') or 'airtel').strip()
    tx_ref = (d.get('tx_ref') or '').strip()

    pending = db.session.execute(
        db.text("SELECT id FROM badge_applications WHERE user_id = :uid AND status = 'pending'"),
        {'uid': current_user.id}
    ).first()
    if pending:
        return jsonify({'error': 'You already have a pending badge application awaiting Admin review.'}), 400

    ok_tx, tx_or_err = _claim_unique_tx_ref(tx_ref, current_user.id)
    if not ok_tx:
        return jsonify({'error': tx_or_err}), 400

    to_em = (getattr(current_user, 'contact_email', '') or getattr(current_user, 'email', '') or '').strip()
    db.session.execute(
        db.text("""INSERT INTO badge_applications (user_id, username, email, payment_method, tx_ref, status)
                   VALUES (:uid, :un, :em, :pm, :tx, 'pending')"""),
        {'uid': current_user.id, 'un': current_user.username, 'em': to_em, 'pm': method, 'tx': tx_or_err}
    )
    db.session.commit()

    _, mail_msg = _send_ad_brevo_email(
        to_em,
        "SA Feed Verified Badge Receipt (Pending Review)",
        f"Blessings {current_user.username},\n\nWe received your Verified Badge payment receipt ({method.upper()} • TxID: {tx_or_err}).\n"
        f"Our Admin team is verifying your Transaction ID and will email you once your badge is approved."
    )
    return jsonify({'status': 'ok', 'msg': f'Receipt submitted for Admin verification! ({mail_msg})'})

@app.route('/api/badge/overview', methods=['GET'])
@login_required
def api_badge_overview():
    _ensure_badge_tables()
    my_app = db.session.execute(
        db.text("SELECT id, payment_method, tx_ref, status FROM badge_applications WHERE user_id = :uid ORDER BY id DESC LIMIT 1"),
        {'uid': current_user.id}
    ).mappings().first()

    u_row = db.session.execute(
        db.text("SELECT COALESCE(is_verified, FALSE), COALESCE(is_admin, FALSE) FROM users WHERE id = :uid"),
        {'uid': current_user.id}
    ).first()
    is_ver = bool((u_row and u_row[0]) or getattr(current_user, 'is_verified', False) or getattr(current_user, 'verified', False))
    is_adm = bool((u_row and u_row[1]) or getattr(current_user, 'is_admin', False))

    apps, users_list = [], []
    if is_adm:
        app_rows = db.session.execute(
            db.text("SELECT id, user_id, username, email, payment_method, tx_ref, status FROM badge_applications ORDER BY CASE status WHEN 'pending' THEN 1 ELSE 2 END, id DESC LIMIT 30")
        ).mappings().all()
        apps = [dict(r) for r in app_rows]

        u_rows = db.session.execute(
            db.text("SELECT id, username, email, COALESCE(is_verified, FALSE) AS is_verified FROM users ORDER BY id DESC LIMIT 40")
        ).mappings().all()
        users_list = [dict(u) for u in u_rows]

    return jsonify({
        'is_verified': is_ver,
        'my_app': dict(my_app) if my_app else None,
        'is_admin': is_adm,
        'applications': apps,
        'users': users_list
    })


@app.route('/api/badge/review', methods=['POST'])
@login_required
def api_badge_review():
    if not getattr(current_user, 'is_admin', False):
        return jsonify({'error': 'Admin access required.'}), 403
    _ensure_badge_tables()
    d = request.get_json(silent=True) or {}
    app_id = int(d.get('app_id') or 0)
    action = (d.get('action') or 'approve').strip()

    row = db.session.execute(
        db.text("SELECT id, user_id, username, email, tx_ref FROM badge_applications WHERE id = :id"),
        {'id': app_id}
    ).mappings().first()
    if not row:
        return jsonify({'error': 'Application not found.'}), 404

    if action == 'approve':
        db.session.execute(db.text("UPDATE badge_applications SET status = 'approved' WHERE id = :id"), {'id': app_id})
        db.session.execute(db.text("UPDATE users SET is_verified = TRUE WHERE id = :uid"), {'uid': row['user_id']})
        u_obj = db.session.get(User, row['user_id'])
        if u_obj:
            if hasattr(u_obj, 'is_verified'): u_obj.is_verified = True
            if hasattr(u_obj, 'verified'): u_obj.verified = True
        db.session.commit()

        _, mail_msg = _send_ad_brevo_email(
            row['email'],
            "Approved: Your SA Feed Verified Badge is Active!",
            f"Blessings {row['username']},\n\nYour payment receipt (TxID: {row['tx_ref']}) has been verified by Admin. Your SA Feed Verified Badge is now active on your profile!"
        )
        return jsonify({'status': 'ok', 'msg': f'Badge approved! ({mail_msg})'})
    else:
        db.session.execute(db.text("UPDATE badge_applications SET status = 'rejected' WHERE id = :id"), {'id': app_id})
        db.session.commit()

        _, mail_msg = _send_ad_brevo_email(
            row['email'],
            "SA Feed Verified Badge Application Update",
            f"Blessings {row['username']},\n\nWe could not verify the payment Transaction ID ({row['tx_ref']}) submitted for your Verified Badge.\n"
            f"Please double-check your payment receipt and submit a valid Transaction ID on your SA Feed homepage."
        )
        return jsonify({'status': 'ok', 'msg': f'Application rejected! ({mail_msg})'})

@app.route('/api/device/token', methods=['POST'])
@login_required
def api_device_token():
    from itsdangerous import URLSafeSerializer
    s = URLSafeSerializer(app.secret_key, salt='sa-device-quick-login')
    token = s.dumps({'uid': current_user.id})
    return jsonify({'status': 'ok', 'device_token': token})

@app.route('/api/device/quick-login', methods=['POST'])
def api_device_quick_login():
    from itsdangerous import URLSafeSerializer, BadSignature
    d = request.get_json(silent=True) or {}
    token = (d.get('device_token') or '').strip()
    if not token:
        return jsonify({'error': 'Missing device token.'}), 400

    s = URLSafeSerializer(app.secret_key, salt='sa-device-quick-login')
    try:
        payload = s.loads(token)
        u = db.session.get(User, int(payload.get('uid') or 0))
        if not u:
            return jsonify({'error': 'Account not found.'}), 404
        login_user(u, remember=True)
        return jsonify({'status': 'ok', 'redirect': url_for('feed')})
    except BadSignature:
        return jsonify({'error': 'Invalid or expired device token.'}), 400


if __name__ == '__main__':
    from waitress import serve
    port = int(os.environ.get('PORT', 10000))
    print(f"Starting SA Feed on 0.0.0.0:{port}", flush=True)
    serve(app, host='0.0.0.0', port=port, threads=8)


#perfect. on full screen disable edit and delete button of the specific post for admin, also disable like and comment button for both admin and user. but enabled all of them upon closing full screen.
#The three recent stories ive posted are showing in story but going beyond the bottom line, they are in egg form not circular. Also add a three finger scroll down feature to refresh homepage. 

#1. Create a free account on Africa's Talking and go to Settings > API Key to copy your key.