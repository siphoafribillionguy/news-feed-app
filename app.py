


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
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

app.secret_key = os.environ.get('SECRET_KEY') 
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
limiter = Limiter(
    get_remote_address,
    app=app,
    #default_limits=["300 per day", "60 per hour"],
    storage_uri="memory://"
)

# 4. Add Browser Security Headers
@app.after_request
def add_security_headers(response):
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
login_manager = LoginManager(app)
login_manager.login_view = 'login'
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

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow)
    posts = db.relationship('Post', backref='author', lazy=True)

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
def send_push_notification(user_ids, title, message, url="/"):
    private_key = os.environ.get('VAPID_PRIVATE_KEY')
    claim_email = os.environ.get('VAPID_CLAIM_EMAIL', 'mailto:admin@newsfeed.com')
    if not private_key or not user_ids:
        return
    # Fix Render single-line env var newlines if needed
    private_key = private_key.replace('\\n', '\n')
    subs = PushSubscription.query.filter(PushSubscription.user_id.in_(user_ids)).all()
    payload = json.dumps({"title": title, "body": message, "url": url})
    for sub in subs:
        try:
            webpush(
                subscription_info=json.loads(sub.subscription_json),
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

# import requests as http_requests

# def send_push_notification(user_ids, title, message):
#     app_id = os.environ.get('ONESIGNAL_APP_ID')
#     api_key = os.environ.get('ONESIGNAL_REST_API_KEY')
#     if not app_id or not api_key or not user_ids:
#         return
#     try:
#         http_requests.post(
#             "https://onesignal.com",
#             headers={
#                 "Authorization": f"Key {api_key}",
#                 "Content-Type": "application/json"
#             },
#             json={
#                 "app_id": app_id,
#                 "include_aliases": {"external_id": [str(uid) for uid in user_ids]},
#                 "target_channel": "push",
#                 "headings": {"en": title},
#                 "contents": {"en": message},
#                 "url": "https://onrender.com"
#             },
#             timeout=5
#         )
#     except Exception as e:
#         print("Push notification error:", e)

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

# def save_compressed_image(file):
#     name, raw_ext = os.path.splitext(file.filename)
#     ext = raw_ext.lstrip('.').lower()
#     base_name = f"{int(datetime.utcnow().timestamp())}_{secure_filename(name)}"
#     if ext == 'gif':
#         filename = f"{base_name}.gif"
#         file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
#         return filename
#     filename = f"{base_name}.jpg"
#     filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
#     img = Image.open(file)
#     if img.mode in ("RGBA", "P"):
#         img = img.convert("RGB")
#     img.thumbnail((1080, 1080))
#     img.save(filepath, "JPEG", optimize=True, quality=80)
#     return filename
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



# @app.route('/login/google')
# def login_google():
#     redirect_uri = url_for('google_callback', _external=True, _scheme='https')
#     return google.authorize_redirect(redirect_uri)
# @app.route('/login/google')
# def login_google():
#     redirect_uri = "".join(["https", "://", "https://onrender.com", "/auth/google/callback"])
#     return google.authorize_redirect(redirect_uri)
# @app.route('/login/google')
# def login_google():
#     redirect_uri = "https://onrender.com"
#     return google.authorize_redirect(redirect_uri)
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
@limiter.limit("10 per minute")
def login():
    if request.method == 'POST':
        username = request.form.get('username').strip()
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            db.session.add(AuthEvent(user_id=user.id, event_type='login'))
            db.session.commit()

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
    selected_cat=selected_cat, vapid_public_key=os.environ.get('VAPID_PUBLIC_KEY', ''))
    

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
    return redirect(url_for('feed') + f'#post-{post.id}')

@app.route('/delete/<int:post_id>', methods=['POST'])
@login_required
def delete_post(post_id):
    post = Post.query.get_or_404(post_id)
    if not current_user.is_admin:
        abort(403)
    if post.image_filename:
        img_path = os.path.join(app.config['UPLOAD_FOLDER'], post.image_filename)
        if os.path.exists(img_path):
            os.remove(img_path)
    db.session.delete(post)
    db.session.commit()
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


@app.route('/api/save-subscription', methods=['POST'])
@login_required
def save_subscription():
    sub_data = json.dumps(request.get_json())
    if not PushSubscription.query.filter_by(subscription_json=sub_data).first():
        db.session.add(PushSubscription(user_id=current_user.id, subscription_json=sub_data))
        db.session.commit()
    return jsonify({'status': 'saved'})

@app.route('/delete_comment/<int:comment_id>', methods=['POST'])
@login_required
def delete_comment(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    if not current_user.is_admin and comment.user_id != current_user.id:
        abort(403)
    post_id = comment.post_id
    db.session.delete(comment)
    db.session.commit()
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
    Like.query.filter_by(user_id=user.id).delete()
    Comment.query.filter_by(user_id=user.id).delete()
    Notification.query.filter_by(user_id=user.id).delete()
    db.session.delete(user)
    db.session.commit()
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

# if __name__ == '__main__':
#     from waitress import serve
#     print("Production server running on http://0.0.0")
#     serve(app, host='0.0.0.0', port=8080, threads=8)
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
#import traceback

# @app.errorhandler(Exception)
# def debug_all_exceptions(e):
#     err = traceback.format_exc()
#     print("CRASH TRACEBACK:\n", err, flush=True)
#     return f"<pre>{err}</pre>", 500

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
        "sha256_cert_fingerprints": ["4B:D6:3A:75:C9:74:A5:3F:C9:FE:D4:61:2B:AE:F3:65:27:BE:38:E2:F2:8C:4B:74:21:FD:AB:AA:12:63:CE:83"]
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

def _ensure_request_schema():
    is_pg = 'postgres' in str(db.engine.url)
    pk = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
    stmts = [
        "ALTER TABLE users ADD COLUMN phone VARCHAR(40)",
        "ALTER TABLE users ADD COLUMN contact_email VARCHAR(120)",
        f"""CREATE TABLE IF NOT EXISTS user_requests (
            id {pk},
            user_id INTEGER NOT NULL,
            category VARCHAR(50) NOT NULL,
            contact_via VARCHAR(20) DEFAULT 'SMS',
            message TEXT NOT NULL,
            status VARCHAR(30) DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )"""
    ]
    for sql in stmts:
        try:
            db.session.execute(db.text(sql))
            db.session.commit()
        except Exception:
            db.session.rollback()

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

        req_list = [{
            'id': r[0], 'username': r[1] or 'Member',
            'avatar': r[2] or '/static/icon-192.png',
            'phone': r[3] or '', 'email': r[4] or '',
            'category': r[5], 'contact_via': r[6],
            'message': r[7], 'status': r[8],
            'time': str(r[9])[11:16] if r[9] and len(str(r[9])) >= 16 else ''
        } for r in rows]
        return jsonify({'registered': is_reg, 'official_phone': official_phone, 'official_email': official_email, 'requests': req_list})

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

# @app.route('/api/test-alerts', methods=['POST'])
# @login_required
# def api_test_alerts():
#     if not current_user.is_admin:
#         return jsonify({'error': 'Admin only'}), 403
#     sms_uri = notify_all_members('Test Alert', 'Live & Bible Study Check', 'Testing Email, Push & SMS delivery', '/')
#     return jsonify({'report': getattr(notify_all_members, 'last_report', 'Done'), 'sms_uri': sms_uri})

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


if __name__ == '__main__':
    from waitress import serve
    port = int(os.environ.get("PORT", 8080))
    print(f"Production server running on port {port}")
    serve(app, host='0.0.0.0', port=port, threads=8)


#working. add a card of a sign language interpreter that can help others with defects. buttons should be iconable. the interpreter should display absolute.  let them choose nterpreter who can be a lady or male, they should interpret songs, videos, read bible, translate user actions, you can add other tools that can help the defect.
#cloudflare dashboard
#https://safeed.bncryptospace.workers.dev/
# export default {
#   async fetch(request) {
#     const url = new URL(request.url);
#     url.hostname = "https://onrender.com";
#     const newReq = new Request(url, request);
#     newReq.headers.set("Host", "https://onrender.com");
#     return fetch(newReq);
#   }
# };
# export default {
#   async fetch(request) {
#     const renderHost = ['news-feed-app-v7lm', 'onrender', 'com'].join('.');
#     const url = new URL(request.url);
#     const workerHost = url.host;

#     url.hostname = renderHost;

#     const newHeaders = new Headers(request.headers);
#     newHeaders.set('Host', renderHost);

#     const modifiedRequest = new Request(url.toString(), {
#       method: request.method,
#       headers: newHeaders,
#       body: request.method !== 'GET' && request.method !== 'HEAD' ? request.body : null,
#       redirect: 'manual'
#     });

#     const response = await fetch(modifiedRequest);
#     const resHeaders = new Headers(response.headers);

#     // Keep Flask redirects (like login/post) on your Cloudflare URL
#     const location = resHeaders.get('Location');
#     if (location && location.includes(renderHost)) {
#       resHeaders.set('Location', location.replace(renderHost, workerHost));
#     }

#     return new Response(response.body, {
#       status: response.status,
#       statusText: response.statusText,
#       headers: resHeaders
#     });
#   }
# };

# Folder PATH listing
# Volume serial number is 3AFD-8DBD
#   C:.
# ├───.venv
# │   └───Scripts
# │       └───Activate
# │           ├───Include
# │           ├───Lib
# │           │   └───site-packages
# │           │       ├───pip
# │           │       │   ├───_internal
# │           │       │   │   ├───build_env
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───cli
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───commands
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───distributions
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───index
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───locations
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───metadata
# │           │       │   │   │   ├───importlib
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───models
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───network
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───operations
# │           │       │   │   │   ├───build
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   ├───install
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───req
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───resolution
# │           │       │   │   │   ├───legacy
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   ├───resolvelib
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───utils
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───vcs
# │           │       │   │   │   └───__pycache__
# │           │       │   │   └───__pycache__
# │           │       │   ├───_vendor
# │           │       │   │   ├───cachecontrol
# │           │       │   │   │   ├───caches
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───certifi
# │           │       │   │   │   ├───tests
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───distlib
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───distro
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───idna
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───msgpack
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───packaging
# │           │       │   │   │   ├───licenses
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───pkg_resources
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───platformdirs
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───pygments
# │           │       │   │   │   ├───filters
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   ├───formatters
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   ├───lexers
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   ├───styles
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───pyproject_hooks
# │           │       │   │   │   ├───_in_process
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───requests
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───resolvelib
# │           │       │   │   │   ├───resolvers
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───rich
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───tomli
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───tomli_w
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───truststore
# │           │       │   │   │   └───__pycache__
# │           │       │   │   ├───urllib3
# │           │       │   │   │   ├───contrib
# │           │       │   │   │   │   ├───emscripten
# │           │       │   │   │   │   │   └───__pycache__
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   ├───http2
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   ├───util
# │           │       │   │   │   │   └───__pycache__
# │           │       │   │   │   └───__pycache__
# │           │       │   │   └───__pycache__
# │           │       │   └───__pycache__
# │           │       └───pip-26.2.2.dist-info
# │           │           └───licenses
# │           │               └───src
# │           │                   └───pip
# │           │                       └───_vendor
# │           │                           ├───cachecontrol
# │           │                           ├───certifi
# │           │                           ├───distlib
# │           │                           ├───distro
# │           │                           ├───idna
# │           │                           ├───msgpack
# │           │                           ├───packaging
# │           │                           ├───pkg_resources
# │           │                           ├───platformdirs
# │           │                           ├───pygments
# │           │                           ├───pyproject_hooks
# │           │                           ├───requests
# │           │                           ├───resolvelib
# │           │                           ├───rich
# │           │                           ├───tomli
# │           │                           ├───tomli_w
# │           │                           ├───truststore
# │           │                           └───urllib3
# │           └───Scripts
# ├───source
# │   ├───Include
# │   ├───Lib
# │   │   └───site-packages
# │   │       ├───pip
# │   │       │   ├───_internal
# │   │       │   │   ├───build_env
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───cli
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───commands
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───distributions
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───index
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───locations
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───metadata
# │   │       │   │   │   ├───importlib
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───models
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───network
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───operations
# │   │       │   │   │   ├───build
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───install
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───req
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───resolution
# │   │       │   │   │   ├───legacy
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───resolvelib
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───utils
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───vcs
# │   │       │   │   │   └───__pycache__
# │   │       │   │   └───__pycache__
# │   │       │   ├───_vendor
# │   │       │   │   ├───cachecontrol
# │   │       │   │   │   ├───caches
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───certifi
# │   │       │   │   │   ├───tests
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───distlib
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───distro
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───idna
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───msgpack
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───packaging
# │   │       │   │   │   ├───licenses
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───pkg_resources
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───platformdirs
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───pygments
# │   │       │   │   │   ├───filters
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───formatters
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───lexers
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───styles
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───pyproject_hooks
# │   │       │   │   │   ├───_in_process
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───requests
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───resolvelib
# │   │       │   │   │   ├───resolvers
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───rich
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───tomli
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───tomli_w
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───truststore
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───urllib3
# │   │       │   │   │   ├───contrib
# │   │       │   │   │   │   ├───emscripten
# │   │       │   │   │   │   │   └───__pycache__
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───http2
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───util
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   └───__pycache__
# │   │       │   └───__pycache__
# │   │       └───pip-26.2.2.dist-info
# │   │           └───licenses
# │   │               └───src
# │   │                   └───pip
# │   │                       └───_vendor
# │   │                           ├───cachecontrol
# │   │                           ├───certifi
# │   │                           ├───distlib
# │   │                           ├───distro
# │   │                           ├───idna
# │   │                           ├───msgpack
# │   │                           ├───packaging
# │   │                           ├───pkg_resources
# │   │                           ├───platformdirs
# │   │                           ├───pygments
# │   │                           ├───pyproject_hooks
# │   │                           ├───requests
# │   │                           ├───resolvelib
# │   │                           ├───rich
# │   │                           ├───tomli
# │   │                           ├───tomli_w
# │   │                           ├───truststore
# │   │                           └───urllib3
# │   └───Scripts
# ├───static
# │   └───uploads
# ├───templates
# ├───venv
# │   ├───Include
# │   ├───Lib
# │   │   └───site-packages
# │   │       ├───blinker
# │   │       │   └───__pycache__
# │   │       ├───blinker-1.9.0.dist-info
# │   │       ├───click
# │   │       │   └───__pycache__
# │   │       ├───click-8.5.1.dist-info
# │   │       │   └───licenses
# │   │       ├───flask
# │   │       │   ├───json
# │   │       │   │   └───__pycache__
# │   │       │   ├───sansio
# │   │       │   │   └───__pycache__
# │   │       │   └───__pycache__
# │   │       ├───flask-3.1.3.dist-info
# │   │       │   └───licenses
# │   │       ├───flask_login
# │   │       │   └───__pycache__
# │   │       ├───Flask_Login-0.6.3.dist-info
# │   │       ├───flask_sqlalchemy
# │   │       │   └───__pycache__
# │   │       ├───flask_sqlalchemy-3.1.1.dist-info
# │   │       ├───itsdangerous
# │   │       │   └───__pycache__
# │   │       ├───itsdangerous-2.2.0.dist-info
# │   │       ├───jinja2
# │   │       │   └───__pycache__
# │   │       ├───jinja2-3.1.6.dist-info
# │   │       │   └───licenses
# │   │       ├───markupsafe
# │   │       │   └───__pycache__
# │   │       ├───markupsafe-3.0.4.dist-info
# │   │       │   └───licenses
# │   │       ├───ngrok
# │   │       │   └───__pycache__
# │   │       ├───ngrok-1.8.0.dist-info
# │   │       │   └───licenses
# │   │       ├───PIL
# │   │       │   └───__pycache__
# │   │       ├───pillow-13.0.0.dist-info
# │   │       │   ├───licenses
# │   │       │   └───sboms
# │   │       ├───pip
# │   │       │   ├───_internal
# │   │       │   │   ├───build_env
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───cli
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───commands
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───distributions
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───exceptions
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───index
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───locations
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───metadata
# │   │       │   │   │   ├───importlib
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───models
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───network
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───operations
# │   │       │   │   │   ├───build
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───install
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───req
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───resolution
# │   │       │   │   │   ├───legacy
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───resolvelib
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───utils
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───vcs
# │   │       │   │   │   └───__pycache__
# │   │       │   │   └───__pycache__
# │   │       │   ├───_vendor
# │   │       │   │   ├───cachecontrol
# │   │       │   │   │   ├───caches
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───certifi
# │   │       │   │   │   ├───tests
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───distlib
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───distro
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───idna
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───msgpack
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───packaging
# │   │       │   │   │   ├───licenses
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───pkg_resources
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───platformdirs
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───pygments
# │   │       │   │   │   ├───filters
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───formatters
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───lexers
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───styles
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───pyproject_hooks
# │   │       │   │   │   ├───_in_process
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───requests
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───resolvelib
# │   │       │   │   │   ├───resolvers
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───rich
# │   │       │   │   │   ├───_unicode_data
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───tomli
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───tomli_w
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───truststore
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───urllib3
# │   │       │   │   │   ├───contrib
# │   │       │   │   │   │   ├───emscripten
# │   │       │   │   │   │   │   └───__pycache__
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───http2
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───util
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   └───__pycache__
# │   │       │   └───__pycache__
# │   │       ├───pip-26.3.dist-info
# │   │       │   └───licenses
# │   │       │       └───src
# │   │       │           └───pip
# │   │       │               └───_vendor
# │   │       │                   ├───cachecontrol
# │   │       │                   ├───certifi
# │   │       │                   ├───distlib
# │   │       │                   ├───distro
# │   │       │                   ├───idna
# │   │       │                   ├───msgpack
# │   │       │                   ├───packaging
# │   │       │                   ├───pkg_resources
# │   │       │                   ├───platformdirs
# │   │       │                   ├───pygments
# │   │       │                   ├───pyproject_hooks
# │   │       │                   ├───requests
# │   │       │                   ├───resolvelib
# │   │       │                   ├───rich
# │   │       │                   ├───tomli
# │   │       │                   ├───tomli_w
# │   │       │                   ├───truststore
# │   │       │                   └───urllib3
# │   │       ├───psycopg
# │   │       │   ├───crdb
# │   │       │   │   └───__pycache__
# │   │       │   ├───pq
# │   │       │   │   └───__pycache__
# │   │       │   ├───types
# │   │       │   │   └───__pycache__
# │   │       │   └───__pycache__
# │   │       ├───psycopg-3.3.9.dist-info
# │   │       │   └───licenses
# │   │       ├───psycopg_binary
# │   │       │   └───__pycache__
# │   │       ├───psycopg_binary-3.3.9.dist-info
# │   │       │   └───licenses
# │   │       ├───psycopg_binary.libs
# │   │       ├───sqlalchemy
# │   │       │   ├───connectors
# │   │       │   │   └───__pycache__
# │   │       │   ├───dialects
# │   │       │   │   ├───mssql
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───mysql
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───oracle
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───postgresql
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───sqlite
# │   │       │   │   │   └───__pycache__
# │   │       │   │   └───__pycache__
# │   │       │   ├───engine
# │   │       │   │   └───__pycache__
# │   │       │   ├───event
# │   │       │   │   └───__pycache__
# │   │       │   ├───ext
# │   │       │   │   ├───asyncio
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───declarative
# │   │       │   │   │   └───__pycache__
# │   │       │   │   └───__pycache__
# │   │       │   ├───future
# │   │       │   │   └───__pycache__
# │   │       │   ├───orm
# │   │       │   │   └───__pycache__
# │   │       │   ├───pool
# │   │       │   │   └───__pycache__
# │   │       │   ├───sql
# │   │       │   │   └───__pycache__
# │   │       │   ├───testing
# │   │       │   │   ├───fixtures
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───plugin
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───suite
# │   │       │   │   │   └───__pycache__
# │   │       │   │   └───__pycache__
# │   │       │   ├───util
# │   │       │   │   └───__pycache__
# │   │       │   └───__pycache__
# │   │       ├───sqlalchemy-2.1.9.dist-info
# │   │       │   └───licenses
# │   │       ├───typing_extensions-4.16.0.dist-info
# │   │       │   └───licenses
# │   │       ├───tzdata
# │   │       │   ├───zoneinfo
# │   │       │   │   ├───Africa
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───America
# │   │       │   │   │   ├───Argentina
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───Indiana
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───Kentucky
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   ├───North_Dakota
# │   │       │   │   │   │   └───__pycache__
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Antarctica
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Arctic
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Asia
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Atlantic
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Australia
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Brazil
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Canada
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Chile
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Etc
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Europe
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Indian
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Mexico
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───Pacific
# │   │       │   │   │   └───__pycache__
# │   │       │   │   ├───US
# │   │       │   │   │   └───__pycache__
# │   │       │   │   └───__pycache__
# │   │       │   └───__pycache__
# │   │       ├───tzdata-2026.6.dist-info
# │   │       │   └───licenses
# │   │       │       └───licenses
# │   │       ├───waitress
# │   │       │   └───__pycache__
# │   │       ├───waitress-3.0.2.dist-info
# │   │       ├───werkzeug
# │   │       │   ├───datastructures
# │   │       │   │   └───__pycache__
# │   │       │   ├───debug
# │   │       │   │   ├───shared
# │   │       │   │   └───__pycache__
# │   │       │   ├───middleware
# │   │       │   │   └───__pycache__
# │   │       │   ├───routing
# │   │       │   │   └───__pycache__
# │   │       │   ├───sansio
# │   │       │   │   └───__pycache__
# │   │       │   ├───wrappers
# │   │       │   │   └───__pycache__
# │   │       │   └───__pycache__
# │   │       ├───werkzeug-3.1.9.dist-info
# │   │       │   └───licenses
# │   │       └───__pycache__
# │   └───Scripts
# └───__pycache__
# 