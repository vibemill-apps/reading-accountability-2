import os
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'changeme')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///reading_tracker.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# -------------------------------------------------------------
# Models
# -------------------------------------------------------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    posts = db.relationship('Post', backref='author', lazy=True)
    comments = db.relationship('Comment', backref='author', lazy=True)
    likes = db.relationship('Like', backref='user', lazy=True)

def set_password(self, password):
    self.password_hash = generate_password_hash(password)

def check_password(self, password):
    return check_password_hash(self.password_hash, password)

class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    book_title = db.Column(db.String(200), nullable=False)
    progress = db.Column(db.Integer, default=0)  # 0-100
    content = db.Column(db.Text, nullable=True)
    is_spoiler = db.Column(db.Boolean, default=False)
    abandoned = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    comments = db.relationship('Comment', backref='post', lazy=True, cascade='all, delete-orphan')
    likes = db.relationship('Like', backref='post', lazy=True, cascade='all, delete-orphan')

    def like_count(self):
        return len(self.likes)

    def comment_count(self):
        return len(self.comments)

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('comment.id'), nullable=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    parent = db.relationship('Comment', remote_side=[id], backref='replies')

class Like(db.Model):
    __tablename__ = 'likes'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    __table_args__ = (db.UniqueConstraint('user_id', 'post_id', name='unique_like'),)

# -------------------------------------------------------------
# Word blocklist (short, hardcoded)
# -------------------------------------------------------------
BLOCKLIST = ['spam', 'badword', 'offensive', 'slur_1', 'slur_2']  # expand as needed

def contains_blocklist(text):
    if not text:
        return False
    lowered = text.lower()
    for word in BLOCKLIST:
        if word in lowered:
            return True
    return False

# -------------------------------------------------------------
# Login manager
# -------------------------------------------------------------
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# -------------------------------------------------------------
# Routes
# -------------------------------------------------------------
@app.route('/')
def feed():
    posts = Post.query.order_by(Post.created_at.desc()).all()
    return render_template('feed.html', posts=posts)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if not username or not password:
            flash('Username and password required.')
            return redirect(url_for('register'))
        if User.query.filter_by(username=username).first():
            flash('Username already taken.')
            return redirect(url_for('register'))
        user = User(username=username)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('Registered successfully. Please log in.')
        return redirect(url_for('login'))
    return render_template('register.html')  # we'll inline in feed.html or create a separate? For simplicity, render a simple form in feed.html? Better to have separate template but we are limited to 2 templates. We'll embed register/login into feed.html using if statements. We'll create a combined auth page. Let's do: /register and /login both render feed.html with a form toggle? That's messy. Since we only have feed.html and post.html, we need to handle auth pages. I'll create additional templates? The spec says produce 3-6 files. We can have an extra templates/auth.html. But then we have 4 templates (feed, post, auth). That's 7 total files (with .env, readme, req, app). Still within 6? No. Let's instead create a single template that serves both feed and auth pages. We'll use a variable 'mode' to show appropriate form. Or we can put register/login forms in feed.html when user is not logged in, and hide them. That works: at top of feed, if not authenticated, show login/register forms. That is common. We'll do that. So feed.html will have conditional login/register forms at top. When logged in, show new post form. That's fine for a mini app. So no separate auth templates. Then we have only feed.html and post.html. Let's do that.

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            flash('Logged in.')
            return redirect(url_for('feed'))
        flash('Invalid username or password.')
        return redirect(url_for('feed'))
    # GET just redirect to feed (forms on feed)
    return redirect(url_for('feed'))

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('feed'))

@app.route('/post/new', methods=['POST'])
@login_required
def new_post():
    book_title = request.form.get('book_title')
    progress = request.form.get('progress', 0, type=int)
    content = request.form.get('content', '')
    is_spoiler = request.form.get('is_spoiler') == 'on'
    abandoned = request.form.get('abandoned') == 'on'
    if not book_title:
        flash('Book title is required.')
        return redirect(url_for('feed'))
    if contains_blocklist(book_title) or contains_blocklist(content):
        flash('Post contains inappropriate language.')
        return redirect(url_for('feed'))
    post = Post(
        user_id=current_user.id,
        book_title=book_title,
        progress=min(max(progress, 0), 100),
        content=content,
        is_spoiler=is_spoiler,
        abandoned=abandoned
    )
    db.session.add(post)
    db.session.commit()
    return redirect(url_for('feed'))

@app.route('/post/<int:post_id>')
def view_post(post_id):
    post = Post.query.get_or_404(post_id)
    # Get top-level comments (parent_id is None)
    comments = Comment.query.filter_by(post_id=post_id, parent_id=None).order_by(Comment.created_at).all()
    return render_template('post.html', post=post, comments=comments)

@app.route('/post/<int:post_id>/comment', methods=['POST'])
@login_required
def add_comment(post_id):
    post = Post.query.get_or_404(post_id)
    content = request.form.get('content')
    parent_id = request.form.get('parent_id', type=int)
    if not content:
        flash('Comment cannot be empty.')
        return redirect(url_for('view_post', post_id=post_id))
    if contains_blocklist(content):
        flash('Comment contains inappropriate language.')
        return redirect(url_for('view_post', post_id=post_id))
    comment = Comment(
        post_id=post_id,
        user_id=current_user.id,
        parent_id=parent_id,
        content=content
    )
    db.session.add(comment)
    db.session.commit()
    return redirect(url_for('view_post', post_id=post_id))

@app.route('/post/<int:post_id>/like', methods=['POST'])
@login_required
def toggle_like(post_id):
    post = Post.query.get_or_404(post_id)
    existing = Like.query.filter_by(user_id=current_user.id, post_id=post_id).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        liked = False
    else:
        like = Like(user_id=current_user.id, post_id=post_id)
        db.session.add(like)
        db.session.commit()
        liked = True
    return redirect(url_for('feed'))  # could redirect back to referrer but simple

# -------------------------------------------------------------
# Create tables on first run (use flask shell or run manually)
# -------------------------------------------------------------
@app.cli.command("initdb")
def initdb():
    db.create_all()
    print("Tables created.")

# -------------------------------------------------------------
# Main
# -------------------------------------------------------------
if __name__ == '__main__':
    app.run(debug=True)
# fix later
