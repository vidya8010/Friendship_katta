
import os
import uuid
from functools import wraps
from pathlib import Path

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session
)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import (
    generate_password_hash, check_password_hash
)
from werkzeug.utils import secure_filename


app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "change-this-to-a-long-random-secret"
)

app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///friendship.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024

BASE_DIR = Path(app.root_path)
UPLOAD_FOLDER = BASE_DIR / "static" / "uploads"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)

db = SQLAlchemy(app)

ALLOWED_EXTENSIONS = {
    "png", "jpg", "jpeg", "gif", "webp", "mp4", "webm", "mov"
}

VIDEO_EXTENSIONS = {"mp4", "webm", "mov"}


# ---------------- DATABASE MODELS ----------------

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)


class Friend(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    image = db.Column(db.String(200), nullable=False)


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    friend_id = db.Column(
        db.Integer, db.ForeignKey("friend.id"), nullable=False
    )
    user_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False
    )
    message = db.Column(db.Text, nullable=False)

    friend = db.relationship("Friend", backref="comments")
    user = db.relationship("User")


class Memory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(20), nullable=False)
    caption = db.Column(db.String(300))
    uploader = db.Column(db.String(100))
    uploaded_at = db.Column(
        db.DateTime, server_default=db.func.now()
    )


# ---------------- HELPER FUNCTIONS ----------------

def login_required(route):
    @wraps(route)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please login first.")
            return redirect(url_for("login"))
        return route(*args, **kwargs)
    return wrapper


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def current_user():
    if "user_id" in session:
        return db.session.get(User, session["user_id"])
    return None


@app.context_processor
def inject_user():
    return {"current_user": current_user()}


# ---------------- HOME PAGE ----------------

@app.route("/")
def home():
    return render_template("index.html")


# ---------------- REGISTER ----------------

# @app.route("/register", methods=["GET", "POST"])
# def register():

#     if request.method == "POST":
#         username = request.form.get("username", "").strip()
#         email = request.form.get("email", "").strip().lower()
#         password = request.form.get("password", "")

#         if not username or not email or len(password) < 8:
#             flash("Enter all details. Password must be at least 8 characters.")
#             return redirect(url_for("register"))

#         existing_user = User.query.filter_by(email=email).first()

#         if existing_user:
#             flash("Email already registered.")
#             return redirect(url_for("register"))

#         user = User(
#             username=username,
#             email=email,
#             password=generate_password_hash(password)
#         )

#         db.session.add(user)
#         db.session.commit()

#         flash("Registration successful! Please login.")
#         return redirect(url_for("login"))

#     return render_template("register.html")


# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password, password):
            session.clear()
            session["user_id"] = user.id
            session["username"] = user.username

            flash("Welcome to Friendship Katta!")
            return redirect(url_for("friends"))

        flash("Invalid email or password.")

    return render_template("login.html")


# ---------------- LOGOUT ----------------

@app.route("/logout")
def logout():
    session.clear()
    flash("You have logged out.")
    return redirect(url_for("home"))


# ---------------- FRIENDS GALLERY ----------------

@app.route("/friends")
@login_required
def friends():

    all_friends = Friend.query.order_by(Friend.id).all()

    return render_template(
        "friends.html",
        friends=all_friends
    )


# ---------------- INDIVIDUAL FRIEND PAGE ----------------

@app.route("/friend/<int:friend_id>", methods=["GET", "POST"])
@login_required
def friend_detail(friend_id):

    friend = db.get_or_404(Friend, friend_id)

    if request.method == "POST":
        message = request.form.get("message", "").strip()

        if message:
            comment = Comment(
                friend_id=friend.id,
                user_id=session["user_id"],
                message=message
            )

            db.session.add(comment)
            db.session.commit()
            flash("Your comment has been added!")

        return redirect(url_for(
            "friend_detail", friend_id=friend.id
        ))

    comments = (
        Comment.query
        .filter_by(friend_id=friend.id)
        .order_by(Comment.id.desc())
        .all()
    )

    return render_template(
        "friend_detail.html",
        friend=friend,
        comments=comments
    )


# ---------------- OUR MEMORIES PAGE ----------------

@app.route("/memories")
def memories():

    all_memories = (
        Memory.query
        .order_by(Memory.uploaded_at.desc())
        .all()
    )

    return render_template(
        "memories.html",
        memories=all_memories
    )


# ---------------- UPLOAD PHOTO / VIDEO ----------------

@app.route("/upload-memory", methods=["POST"])
def upload_memory():

    file = request.files.get("file")
    caption = request.form.get("caption", "").strip()
    uploader = request.form.get("uploader", "").strip()

    if not file or file.filename == "":
        flash("Please select a photo or video.")
        return redirect(url_for("memories"))

    if not allowed_file(file.filename):
        flash("File type not allowed.")
        return redirect(url_for("memories"))

    original_name = secure_filename(file.filename)
    extension = original_name.rsplit(".", 1)[1].lower()

    # Generate a unique filename
    new_filename = f"{uuid.uuid4().hex}.{extension}"

    file.save(
        os.path.join(app.config["UPLOAD_FOLDER"], new_filename)
    )

    file_type = (
        "video" if extension in VIDEO_EXTENSIONS else "image"
    )

    memory = Memory(
        filename=new_filename,
        file_type=file_type,
        caption=caption[:300],
        uploader=uploader[:100] or "A Friend"
    )

    db.session.add(memory)
    db.session.commit()

    flash("Your memory has been uploaded ❤️")
    return redirect(url_for("memories"))



# ---------------- DATABASE INITIALIZATION ----------------


def initialize_database():

    db.create_all()

    friends_data = [
        ("Tanu", "tanu.png"),
        ("Reva", "reva.png"),
        ("Shiva", "shiva.png"),
        ("Gayu", "gayu.png"),
        ("Sakshu", "sakshi.png"),
        ("Rooo", "roo.png"),
        ("Gaurii", "gauri.png"),
        ("Ritesh", "ritesh.png"),
        ("Sanpada", "sampi.png"),
        ("Arti", "arti.png"),
        ("Vidya", "vidya.png"),
        ("Kallu", "kallu.png"),
        ("Vaibhav", "vaibhav.png"),
        ("Anju", "anju.png"),
        ("Vaishali", "vaishali.png"),
        ("Arjun", "arjun.png")
    ]

    for index, (name, photo) in enumerate(friends_data, start=1):

        friend = db.session.get(Friend, index)

        if friend is None:
            friend = Friend(id=index, name=name, image="friends/" + photo)
            db.session.add(friend)
        else:
            friend.name = name
            friend.image = "friends/" + photo

    db.session.commit()

# ---------------- RUN APPLICATION ----------------

if __name__ == "__main__":

    with app.app_context():
        initialize_database()

    app.run(debug=True)
