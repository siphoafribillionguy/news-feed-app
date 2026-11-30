#py -m venv venv
#.\venv\Scripts\activate
#pip install Flask Flask-SQLAlchemy "psycopg[binary]"
#pip install Pillow
#pip install ngrok

#python app.py
#On powershell 
#Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
#python.exe -m pip install --upgrade pip
#services.msc
#listening ports check
#netstat -ano | findstr 5000
#checking server status manually: cd "C:\Program Files\PostgreSQL\<your-version>\bin"
#pg_ctl.exe status -D "C:\Program Files\PostgreSQL\<your-version>\data"
#starting server manually: pg_ctl.exe start -D "C:\Program Files\PostgreSQL\<your-version>\data"

#running server manually at some elapse time: cd "C:\Program Files\PostgreSQL\19\bin"
#pg_ctl.exe start -D "C:\Program Files\PostgreSQL\19\data" -t 
#reload file in cmd
#pg_ctl.exe reload -D "C:\Program Files\PostgreSQL\19\data"
#database query for change 
#ALTER USER postgres WITH PASSWORD '1234';

#imports
#pip install Flask Flask-SQLAlchemy "psycopg[binary]"
#pip install Flask-Login
#deployment server
#pip install waitress
#ipconfig :  192.168.1.184

#http://192.168.1.184:8080
#allow 8080 on windows powershell
#New-NetFirewallRule -DisplayName "Flask News Feed 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow
#check python link: python -c "import sys; print(sys.base_prefix + '\\python.exe')"
#resetting database tables: 
#python -c "from app import app, db; app.app_context().push(); db.drop_all(); db.create_all(); print('Tables reset successfully!')"
#downloading zip file of ngrok:
#curl -L https://equinox.io -o ngrok.zip
#extracting into folder:
#tar -xf ngrok.zip
#python download:
#python -c "import urllib.request, zipfile; urllib.request.urlretrieve('https://ngrok.com', 'ngrok.zip'); zipfile.ZipFile('ngrok.zip').extractall(); print('ngrok.exe extracted successfully!')"

#config app on localwifi network
#internet: cloudflared
#cmd: cloudflared tunnel --url http://localhost:8080
#
#"C:\Program Files (x86)\cloudflared\cloudf"C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --protocol http2 --url http://127.0.0.1:8080
#lared.exe" tunnel --url http://localhost:8080
#"C:\Program Files\cloudflared\cloudflared.exe" tunnel --url http://localhost:8080

#https://egg-pension-nec-forget.trycloudflare.com

#ngrok endpoint for cmd
#ngrok http 8080 --url https://surprise-entrench-capricorn.ngrok-free.dev
#ngrok authtoken
#finding authtoken link
#https://dashboard.ngrok.com/get-started/your-authtoken
#3MnXlIKk2rEkMo31mfPzPw5csHg_3V43T1sLnCbLCNXSGYgjz
#run: 
#python -m ngrok http 8080 --authtoken 3MnXlIKk2rEkMo31mfPzPw5csHg_3V43T1sLnCbLCNXSGYgjz --url surprise-entrench-capricorn.ngrok-free.dev
#python -c "import ngrok, time; listener = ngrok.forward(8080, authtoken='3MnXlIKk2rEkMo31mfPzPw5csHg_3V43T1sLnCbLCNXSGYgjz', domain='surprise-entrench-capricorn.ngrok-free.dev'); print('LIVE AT:', listener.url()); time.sleep(999999)"
#error msg check: python -u -c "import ngrok, time; listener = ngrok.forward('127.0.0.1:8080', authtoken='3MnXlIKk2rEkMo31mfPzPw5csHg_3V43T1sLnCbLCNXSGYgjz', domain='surprise-entrench-capricorn.ngrok-free.dev'); print('LIVE AT:', listener.url()); time.sleep(999999)"

#project
#


import os
from datetime import datetime
from PIL import Image
from flask import Flask, render_template, request, redirect, url_for, flash, abort, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-this-to-a-long-random-secret-key')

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
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024

UPLOAD_FOLDER = os.path.join('static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    posts = db.relationship('Post', backref='author', lazy=True)

class Post(db.Model):
    __tablename__ = 'posts'
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=True)
    image_filename = db.Column(db.String(256), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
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
    message = db.Column(db.String(255), nullable=False)
    post_id = db.Column(db.Integer, nullable=True)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

with app.app_context():
    db.create_all()

def allowed_file(filename):
    name, ext = os.path.splitext(filename)
    return ext.lstrip('.').lower() in ALLOWED_EXTENSIONS

def save_compressed_image(file):
    name, raw_ext = os.path.splitext(file.filename)
    ext = raw_ext.lstrip('.').lower()
    base_name = f"{int(datetime.utcnow().timestamp())}_{secure_filename(name)}"
    if ext == 'gif':
        filename = f"{base_name}.gif"
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
        return filename
    filename = f"{base_name}.jpg"
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    img = Image.open(file)
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img.thumbnail((1080, 1080))
    img.save(filepath, "JPEG", optimize=True, quality=80)
    return filename


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username').strip()
        password = request.form.get('password')
        if User.query.filter_by(username=username).first():
            flash('Username already exists.')
            return redirect(url_for('register'))
        first_user = User.query.count() == 0
        new_user = User(username=username, password_hash=generate_password_hash(password), is_admin=first_user)
        db.session.add(new_user)
        db.session.commit()
        login_user(new_user)
        return redirect(url_for('feed'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username').strip()
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('feed'))
        flash('Invalid username or password.')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))
@app.route('/', methods=['GET', 'POST'])
@login_required
def feed():
    if request.method == 'POST':
        if not current_user.is_admin:
            abort(403)
        content = request.form.get('content', '').strip()
        file = request.files.get('photo')
        filename = save_compressed_image(file) if (file and file.filename != '' and allowed_file(file.filename)) else None
        if content or filename:
            new_post = Post(content=content, image_filename=filename, author=current_user)
            db.session.add(new_post)
            db.session.commit()
            members = User.query.filter(User.id != current_user.id).all()
            for m in members:
                db.session.add(Notification(user_id=m.id, message=f"{current_user.username} shared a new post.", post_id=new_post.id))
            db.session.commit()
        return redirect(url_for('feed'))

    page = request.args.get('page', 1, type=int)
    pagination = Post.query.order_by(Post.created_at.desc()).paginate(page=page, per_page=10, error_out=False)
    latest_post = Post.query.order_by(Post.id.desc()).first()
    latest_id = latest_post.id if latest_post else 0
    return render_template('index.html', posts=pagination.items, pagination=pagination, latest_id=latest_id)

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
    return jsonify({
        'id': comment.id,
        'username': current_user.username,
        'initial': current_user.username.upper(),
        'text': comment.text,
        'count': len(post.comments)
    })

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
            'time': n.created_at.strftime('%H:%M')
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

# if __name__ == '__main__':
#     from waitress import serve
#     print("Production server running on http://0.0.0")
#     serve(app, host='0.0.0.0', port=8080, threads=8)
    
if __name__ == '__main__':
    from waitress import serve
    port = int(os.environ.get("PORT", 8080))
    print(f"Production server running on port {port}")
    serve(app, host='0.0.0.0', port=port, threads=8)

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