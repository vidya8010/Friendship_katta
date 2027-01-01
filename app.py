import os
import uuid
from functools import wraps
from pathlib import Path
from datetime import datetime
from io import BytesIO
from flask import send_file, abort

from flask import (Flask, render_template, request, redirect,url_for, flash, session)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import (generate_password_hash, check_password_hash)
from werkzeug.utils import secure_filename


# ---------------- FLASK CONFIGURATION ----------------

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "change-this-secret-key"
)

app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024

BASE_DIR = Path(app.root_path)

# ---------------- DATABASE CONFIGURATION ----------------
# Render: set DATABASE_URL to the Neon PostgreSQL connection string.
# Local development: falls back to SQLite in the Flask instance folder.
#
# IMPORTANT: Keep DATABASE_URL in Render Environment Variables.
# Do not paste database passwords into this source file.

INSTANCE_DIR = Path(app.instance_path)
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

if DATABASE_URL:
    # Convert standard PostgreSQL URLs to the Psycopg 3 SQLAlchemy driver.
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace(
            "postgres://", "postgresql+psycopg://", 1
        )
    elif DATABASE_URL.startswith("postgresql://"):
        DATABASE_URL = DATABASE_URL.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )

    app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }
else:
    DB_PATH = INSTANCE_DIR / "friendship_katta.db"
    app.config["SQLALCHEMY_DATABASE_URI"] = (
        "sqlite:///" + DB_PATH.as_posix()
    )
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "connect_args": {"check_same_thread": False}
    }

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


# ---------------- UPLOAD CONFIGURATION ----------------

UPLOAD_FOLDER = BASE_DIR / "static" / "uploads"
GROUP_FOLDER = UPLOAD_FOLDER / "groups"
MEMBER_FOLDER = UPLOAD_FOLDER / "members"

for folder in [UPLOAD_FOLDER, GROUP_FOLDER, MEMBER_FOLDER]:
    folder.mkdir(parents=True, exist_ok=True)

app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)

ALLOWED_EXTENSIONS = {
    "png", "jpg", "jpeg", "gif", "webp",
    "mp4", "webm", "mov"
}

IMAGE_EXTENSIONS = {
    "png", "jpg", "jpeg", "gif", "webp"
}

VIDEO_EXTENSIONS = {
    "mp4", "webm", "mov"
}


# ---------------- DATABASE MODELS ----------------

class Our_group(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    group_name = db.Column(db.String(80),nullable=False,unique=True)
    group_photo = db.Column(db.String(255),nullable=False)
    group_password = db.Column(db.String(255),nullable=False)
    created_at = db.Column(db.DateTime,default=datetime.utcnow)
    members = db.relationship("User",backref="group",lazy=True,cascade="all, delete-orphan")
    group_access_password = db.Column(db.String(255), nullable=True)
    group_photo_data = db.Column(db.LargeBinary, nullable=True)
    group_photo_mime = db.Column(db.String(100), nullable=True)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer,db.ForeignKey("our_group.id"),nullable=False)
    name = db.Column(db.String(100),nullable=False)
    email = db.Column(db.String(120),nullable=True)
    photo = db.Column(db.String(255),nullable=True)
    photo_data = db.Column(db.LargeBinary, nullable=True)
    photo_mime = db.Column(db.String(100), nullable=True)
    password = db.Column(db.String(255),nullable=False)
    role = db.Column(db.String(20),nullable=False)

class Friend(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100),nullable=False)
    image = db.Column(db.String(200),nullable=False)


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    friend_id = db.Column(db.Integer,db.ForeignKey("friend.id"),nullable=False)
    user_id = db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    message = db.Column(db.Text, nullable=False)
    friend = db.relationship("Friend",backref="comments")
    user = db.relationship("User")


class Memory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255),nullable=False)
    file_data = db.Column(db.LargeBinary, nullable=True)
    mime_type = db.Column(db.String(100), nullable=True)
    file_type = db.Column(db.String(20),nullable=False)
    caption = db.Column( db.String(300))
    uploader = db.Column(db.String(100))
    uploader_id = db.Column(
    db.Integer,
    db.ForeignKey("user.id"),
    nullable=True
)
    uploaded_at = db.Column(db.DateTime,server_default=db.func.now())

class MemberComment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    user_id = db.Column(db.Integer,db.ForeignKey("user.id"),nullable=False)
    message = db.Column(db.Text,nullable=False)
    member = db.relationship("User",foreign_keys=[member_id])
    user = db.relationship("User",foreign_keys=[user_id])

# ---------------- HELPER FUNCTIONS ----------------

def login_required(route):
    @wraps(route)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please login first.")
            return redirect(url_for("choose_group"))
        return route(*args, **kwargs)
    return wrapper

def allowed_file(filename):

    if not filename or "." not in filename:
        return False

    extension = filename.rsplit(".", 1)[1].lower()

    return extension in ALLOWED_EXTENSIONS


def current_user():

    if "user_id" in session:
        return db.session.get(User, session["user_id"])

    return None


@app.context_processor
def inject_user():

    return {
        "current_user": current_user()
    }


def save_uploaded_photo(file, folder, member_name=None):

    if not file or not file.filename:
        return None

    original_name = secure_filename(file.filename)

    if not original_name or "." not in original_name:
        return None

    extension = original_name.rsplit(".", 1)[1].lower()

    # Group/member photos should be images only.
    if extension not in IMAGE_EXTENSIONS:
        return None

    os.makedirs(folder, exist_ok=True)

    if member_name:
        safe_name = secure_filename(member_name.lower())

        if not safe_name:
            safe_name = uuid.uuid4().hex

        filename = f"{safe_name}_{uuid.uuid4().hex[:8]}.{extension}"
    else:
        filename = f"{uuid.uuid4().hex}.{extension}"

    file_path = os.path.join(str(folder), filename)

    file.save(file_path)

    return filename


# ---------------- START PAGE ----------------

@app.route("/")
def start():
    return render_template("startpage.html")


# ---------------- CREATE GROUP ----------------

@app.route("/create_group", methods=["GET", "POST"])
def create_group():

    if request.method == "POST":

        group_name = request.form.get("group_name", "").strip()
        admin_name = request.form.get("admin_name", "").strip()
        admin_email = request.form.get("admin_email", "").strip().lower()
        admin_password = request.form.get("admin_password", "")
        confirm_admin_password = request.form.get("confirm_admin_password", "")
        group_password = request.form.get("group_password", "")
        confirm_group_password = request.form.get("confirm_group_password", "")
        group_access_password = request.form.get("group_access_password", "")
        confirm_group_access_password = request.form.get("confirm_group_access_password", "")
        friend1_password = request.form.get("friend1_password", "")
        confirm_friend1_password = request.form.get("confirm_friend1_password", "")
        friend2_password = request.form.get("friend2_password", "")
        confirm_friend2_password = request.form.get("confirm_friend2_password", "")
        friend1_name = request.form.get("friend1_name", "").strip()
        friend2_name = request.form.get("friend2_name", "").strip()

        if not all([
            group_name,
            admin_name,
            admin_email,
            admin_password,
            group_password,
            friend1_name,
            friend2_name,
            friend1_password,
            friend2_password
        ]):
            flash("Please fill all required fields.", "error")
            return redirect(url_for("create_group"))

        if admin_password != confirm_admin_password:
            flash("Admin passwords do not match!", "error")
            return redirect(url_for("create_group"))

        if len(admin_password) < 8:
            flash("Admin password must be at least 8 characters.", "error")
            return redirect(url_for("create_group"))

        if group_password != confirm_group_password:
            flash("Group passwords do not match!", "error")
            return redirect(url_for("create_group"))

        if len(group_password) < 8:
            flash("Group password must be at least 8 characters.", "error")
            return redirect(url_for("create_group"))

        if friend1_password != confirm_friend1_password:
            flash("Friend 1 passwords do not match!", "error")
            return redirect(url_for("create_group"))

        if len(friend1_password) < 8:
            flash("Friend 1 password must be at least 8 characters.", "error")
            return redirect(url_for("create_group"))

        if friend2_password != confirm_friend2_password:
            flash("Friend 2 passwords do not match!", "error")
            return redirect(url_for("create_group"))

        if len(friend2_password) < 8:
            flash("Friend 2 password must be at least 8 characters.", "error")
            return redirect(url_for("create_group"))

        if group_access_password != confirm_group_access_password:
            flash("Group Access Passwords do not match!", "error")
            return redirect(url_for("create_group"))
        
        existing_group = Our_group.query.filter_by(group_name=group_name).first()

        if existing_group:
            flash("This group name already exists!", "error")
            return redirect(url_for("create_group"))

        existing_admin = User.query.filter_by(email=admin_email).first()

        if existing_admin:
            flash("This email is already registered!", "error")
            return redirect(url_for("create_group"))

        group_photo_file = request.files.get("group_photo")
        admin_photo_file = request.files.get("admin_photo")
        friend1_photo_file = request.files.get("friend1_photo")
        friend2_photo_file = request.files.get("friend2_photo")

        if not all([
            group_photo_file,
        ]):
            flash("Please upload group photo.", "error")
            return redirect(url_for("create_group"))

        saved_files = []

        try:

            group_photo = save_uploaded_photo(
                group_photo_file,
                GROUP_FOLDER
            )

            admin_photo = save_uploaded_photo(
                admin_photo_file,
                MEMBER_FOLDER,
                admin_name
            )

            friend1_photo = save_uploaded_photo(
                friend1_photo_file,
                MEMBER_FOLDER,
                friend1_name
            )

            friend2_photo = save_uploaded_photo(
                friend2_photo_file,
                MEMBER_FOLDER,
                friend2_name
            )

            if not all([
                group_photo,
                admin_photo,
                friend1_photo,
                friend2_photo
            ]):
                flash("Please upload valid image files.", "error")
                return redirect(url_for("create_group"))

            saved_files = [
                os.path.join(str(GROUP_FOLDER), group_photo),
                os.path.join(str(MEMBER_FOLDER), admin_photo),
                os.path.join(str(MEMBER_FOLDER), friend1_photo),
                os.path.join(str(MEMBER_FOLDER), friend2_photo)
            ]

            new_group = Our_group(
                group_name=group_name,
                group_photo="uploads/groups/" + group_photo,
                group_photo_data=open(os.path.join(str(GROUP_FOLDER), group_photo), "rb").read(),
                group_photo_mime=f"image/{'jpeg' if group_photo.rsplit('.', 1)[1].lower() in ('jpg', 'jpeg') else group_photo.rsplit('.', 1)[1].lower()}",
                group_access_password=generate_password_hash(group_access_password),
                group_password=generate_password_hash(group_password)
            )

            db.session.add(new_group)
            db.session.flush()

            admin = User(
                group_id=new_group.id,
                name=admin_name,
                email=admin_email,
                photo="uploads/members/" + admin_photo,
                photo_data=open(os.path.join(str(MEMBER_FOLDER), admin_photo), "rb").read(),
                photo_mime=f"image/{'jpeg' if admin_photo.rsplit('.', 1)[1].lower() in ('jpg', 'jpeg') else admin_photo.rsplit('.', 1)[1].lower()}",
                password=generate_password_hash(admin_password),
                role="admin"
            )

            friend1 = User(
                group_id=new_group.id,
                name=friend1_name,
                photo="uploads/members/" + friend1_photo,
                photo_data=open(os.path.join(str(MEMBER_FOLDER), friend1_photo), "rb").read(),
                photo_mime=f"image/{'jpeg' if friend1_photo.rsplit('.', 1)[1].lower() in ('jpg', 'jpeg') else friend1_photo.rsplit('.', 1)[1].lower()}",
                password=generate_password_hash(friend1_password),
                role="member"
            )

            friend2 = User(
                group_id=new_group.id,
                name=friend2_name,
                photo="uploads/members/" + friend2_photo,
                photo_data=open(os.path.join(str(MEMBER_FOLDER), friend2_photo), "rb").read(),
                photo_mime=f"image/{'jpeg' if friend2_photo.rsplit('.', 1)[1].lower() in ('jpg', 'jpeg') else friend2_photo.rsplit('.', 1)[1].lower()}",
                password=generate_password_hash(friend2_password),
                role="member"
            )

            db.session.add_all([
                admin,
                friend1,
                friend2
            ])

            db.session.commit()

            flash(
                "Your Friendship Group Created Successfully! ❤️",
                "success"
            )

            return redirect(url_for("admin_login"))

        except Exception:

            db.session.rollback()

            for saved_file in saved_files:
                if os.path.exists(saved_file):
                    try:
                        os.remove(saved_file)
                    except OSError:
                        app.logger.exception(
                            "Could not remove uploaded group photo"
                        )

            app.logger.exception("Group creation failed")

            flash(
                "Group registration failed. Please try again.",
                "error"
            )

            return redirect(url_for("create_group"))

    return render_template("create_group.html")


# ---------------- ADMIN LOGIN ----------------

@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        group_name = request.form.get("group_name", "").strip()
        password = request.form.get("password", "")
        group = Our_group.query.filter_by(group_name=group_name).first()

        #It check group name and password
        if group and check_password_hash(group.group_password,password):
            admin = User.query.filter_by(group_id=group.id,role="admin").first()
            if admin:
                session.clear()
                session["admin_id"] = admin.id
                session["group_id"] = group.id
                flash(
                    "Welcome to your Admin Dashboard! ❤️",
                    "success"
                )
                return redirect(url_for("admin_dashboard"))
        flash("Invalid Group Name or Password!","error")
    return render_template("admin_login.html")


# ---------------- ADMIN DASHBOARD ----------------

@app.route("/admin-dashboard")
def admin_dashboard():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))
    admin = User.query.filter_by(
        id=session["admin_id"],
        role="admin"
    ).first()

    if not admin:
        session.clear()
        return redirect(url_for("admin_login"))
    group = Our_group.query.filter_by(id=admin.group_id).first()
    if not group:
        session.clear()
        return redirect(url_for("admin_login"))

    members = User.query.filter_by(group_id=group.id).all()

    return render_template(
        "admin_dashboard.html",
        admin_name=admin.name,
        group=group,
        members=members
    )


# ---------------- ADD MEMBER ----------------

@app.route("/add-member", methods=["POST"])
def add_member():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))
    admin = User.query.filter_by(id=session["admin_id"],role="admin").first()
    if not admin:
        session.clear()
        return redirect(url_for("admin_login"))
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not name or not password:
        flash("Please enter member name and password.", "error")
        return redirect(url_for("admin_dashboard"))

    if len(password) < 8:
        flash("Password must be at least 8 characters.", "error")
        return redirect(url_for("admin_dashboard"))

    photo_file = request.files.get("photo")
    photo_filename = None

    if photo_file and photo_file.filename:
        photo_filename = save_uploaded_photo(photo_file,MEMBER_FOLDER,name)

        if not photo_filename:
            flash("Invalid member photo!", "error")
            return redirect(url_for("admin_dashboard"))

    try:
        new_member = User(
            group_id=admin.group_id,
            name=name,
            email=email or None,
            password=generate_password_hash(password),
            photo=(
                "uploads/members/" + photo_filename
                if photo_filename else None
            ),
            photo_data=(
                open(os.path.join(str(MEMBER_FOLDER), photo_filename), "rb").read()
                if photo_filename else None
            ),
            photo_mime=(
                f"image/{'jpeg' if photo_filename and photo_filename.rsplit('.', 1)[1].lower() in ('jpg', 'jpeg') else photo_filename.rsplit('.', 1)[1].lower()}"
                if photo_filename else None
            ),
            role="member"
        )

        db.session.add(new_member)
        db.session.commit()

        # flash(
        #     "New member added successfully! ❤️",
        #     "success"
        # )

    except Exception:

        db.session.rollback()
        app.logger.exception("Add member failed")
        flash("Could not add member.", "error")
    return redirect(url_for("admin_dashboard"))


# ---------------- DELETE MEMBER ----------------

@app.route("/delete-member/<int:member_id>", methods=["POST"])
def delete_member(member_id):
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    admin = User.query.filter_by(
        id=session["admin_id"],
        role="admin"
    ).first()

    if not admin:
        session.clear()
        return redirect(url_for("admin_login"))

    member = User.query.filter_by(
        id=member_id,
        group_id=admin.group_id
    ).first()

    if not member:
        flash("Member not found!", "error")
        return redirect(url_for("admin_dashboard"))

    if member.role == "admin":
        flash("Admin cannot be deleted!", "error")
        return redirect(url_for("admin_dashboard"))

    try:

        db.session.delete(member)
        db.session.commit()

        flash(
            "Member deleted successfully!",
            "success"
        )

    except Exception:

        db.session.rollback()
        app.logger.exception("Delete member failed")

        flash("Could not delete member.", "error")

    return redirect(url_for("admin_dashboard"))


# ---------------- CHANGE GROUP PHOTO ----------------

@app.route("/change_group_photo", methods=["POST"])
def change_group_photo():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    admin = User.query.filter_by(
        id=session["admin_id"],
        role="admin"
    ).first()

    if not admin:
        session.clear()
        return redirect(url_for("admin_login"))

    group = Our_group.query.filter_by(
        id=admin.group_id
    ).first()

    if not group:
        return redirect(url_for("admin_login"))

    photo_file = request.files.get("group_photo")

    if not photo_file or not photo_file.filename:
        flash("Please select a group photo!", "error")
        return redirect(url_for("admin_dashboard"))

    filename = save_uploaded_photo(
        photo_file,
        GROUP_FOLDER
    )

    if not filename:
        flash("Invalid photo format!", "error")
        return redirect(url_for("admin_dashboard"))

    try:

        group.group_photo = "uploads/groups/" + filename
        group.group_photo_data = open(os.path.join(str(GROUP_FOLDER), filename), "rb").read()
        ext = filename.rsplit(".", 1)[1].lower()
        group.group_photo_mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
        db.session.commit()

        flash(
            "Group photo updated successfully! 💗",
            "success"
        )

    except Exception:

        db.session.rollback()
        app.logger.exception("Change group photo failed")

        flash("Could not update group photo.", "error")

    return redirect(url_for("admin_dashboard"))


# ---------------- UPDATE MEMBER PHOTO BY ADMIN ----------------

@app.route("/update-member-photo/<int:member_id>", methods=["POST"])
def update_member_photo(member_id):

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    admin = User.query.filter_by(
        id=session["admin_id"],
        role="admin"
    ).first()

    if not admin:
        session.clear()
        return redirect(url_for("admin_login"))

    # Only members belonging to this admin's group
    member = User.query.filter_by(
        id=member_id,
        group_id=admin.group_id
    ).first()

    if not member:
        flash("Member not found!", "error")
        return redirect(url_for("admin_dashboard"))

    photo_file = request.files.get("photo")

    if not photo_file or not photo_file.filename:
        flash("Please select a photo.", "error")
        return redirect(url_for("admin_dashboard"))

    filename = save_uploaded_photo(
        photo_file,
        MEMBER_FOLDER,
        member.name
    )

    if not filename:
        flash("Please select a valid image.", "error")
        return redirect(url_for("admin_dashboard"))

    try:
        file_path = os.path.join(
            str(MEMBER_FOLDER),
            filename
        )

        with open(file_path, "rb") as f:
            photo_data = f.read()

        ext = filename.rsplit(".", 1)[1].lower()

        member.photo = "uploads/members/" + filename
        member.photo_data = photo_data
        member.photo_mime = (
            "image/jpeg"
            if ext in ("jpg", "jpeg")
            else f"image/{ext}"
        )

        db.session.commit()

        flash(
            f"{member.name}'s photo updated successfully! ❤️",
            "success"
        )

    except Exception:
        db.session.rollback()
        app.logger.exception("Member photo update failed")
        flash("Could not update member photo.", "error")

    return redirect(url_for("admin_dashboard"))

# ---------------- CHOOSE GROUP ----------------

@app.route("/choose-group")
def choose_group():

    groups = Our_group.query.all()

    return render_template(
        "choose_group.html",
        groups=groups
    )


# ---------------- GROUP ACCESS PASSWORD ----------------

@app.route("/group-access/<int:group_id>", methods=["GET", "POST"])
def group_access(group_id):
    group = Our_group.query.get_or_404(group_id)

    if request.method == "POST":
        password = request.form.get("group_password", "")

        if group.group_access_password and check_password_hash(
            group.group_access_password, password
        ):
            session["verified_group_id"] = group.id
            flash("Group access verified successfully!", "success")
            return redirect(url_for("member_login_page"))

        flash("Incorrect Group Access Password!", "error")

    return render_template("group_access.html", group=group)
# ---------------- MEMBER LOGIN PAGE ----------------

@app.route("/member-login")
def member_login_page():

    group_id = session.get("verified_group_id")

    if not group_id:
        flash("Please enter Group Access Password first!", "error")
        return redirect(url_for("choose_group"))

    group = Our_group.query.get_or_404(group_id)

    members = User.query.filter_by(
        group_id=group.id
    ).all()

    return render_template(
        "member_login.html",
        group=group,
        members=members
    )
# ---------------- RESET MEMBER PASSWORDS ----------------

@app.route("/reset-member-passwords", methods=["GET", "POST"])
def reset_member_passwords():

    if request.method == "POST":

        group_name = request.form.get(
            "group_name", ""
        ).strip()

        group = Our_group.query.filter_by(
            group_name=group_name
        ).first()

        if not group:
            flash("Group not found!", "error")
            return redirect(url_for("reset_member_passwords"))

        admin = User.query.filter_by(
            group_id=group.id,
            role="admin"
        ).first()

        friends = User.query.filter_by(
            group_id=group.id,
            role="member"
        ).order_by(User.id).all()

        if not admin or len(friends) < 2:
            flash("Group members not found!", "error")
            return redirect(url_for("reset_member_passwords"))

        admin_password = request.form.get(
            "admin_password", ""
        )

        friend1_password = request.form.get(
            "friend1_password", ""
        )

        friend2_password = request.form.get(
            "friend2_password", ""
        )

        if not all([
            admin_password,
            friend1_password,
            friend2_password
        ]):
            flash("Please enter all passwords.", "error")
            return redirect(url_for("reset_member_passwords"))

        if min(
            len(admin_password),
            len(friend1_password),
            len(friend2_password)
        ) < 8:
            flash("All passwords must be at least 8 characters.", "error")
            return redirect(url_for("reset_member_passwords"))

        try:

            admin.password = generate_password_hash(
                admin_password
            )

            friends[0].password = generate_password_hash(
                friend1_password
            )

            friends[1].password = generate_password_hash(
                friend2_password
            )

            db.session.commit()

            flash(
                "All three passwords updated successfully!",
                "success"
            )

            return redirect(url_for("admin_login"))

        except Exception:

            db.session.rollback()
            app.logger.exception("Password reset failed")

            flash("Password reset failed.", "error")

    return render_template("reset_member_passwords.html")


# ---------------- DELETE GROUP ----------------


# ---------------- DELETE GROUP ----------------

@app.route("/delete-group", methods=["POST"])
def delete_group():

    if "admin_id" not in session:
        flash("Please login as Admin first!", "error")
        return redirect(url_for("admin_login"))

    admin = User.query.filter_by(
        id=session["admin_id"],
        role="admin"
    ).first()

    if not admin:
        session.clear()
        flash("Unauthorized access!", "error")
        return redirect(url_for("admin_login"))

    group = Our_group.query.filter_by(
        id=admin.group_id
    ).first()

    if not group:
        flash("Group not found!", "error")
        return redirect(url_for("admin_login"))

    try:
        group_id = group.id
        group_name = group.group_name

        # Get all users of this group
        member_ids = [
            user.id for user in User.query.filter_by(
                group_id=group_id
            ).all()
        ]

        # Delete related MemberComment records
        if member_ids:
            MemberComment.query.filter(
                db.or_(
                    MemberComment.member_id.in_(member_ids),
                    MemberComment.user_id.in_(member_ids)
                )
            ).delete(synchronize_session=False)

            # Delete related Comment records
            Comment.query.filter(
                Comment.user_id.in_(member_ids)
            ).delete(synchronize_session=False)

        # Delete group (cascade deletes its Users)
        db.session.delete(group)

        # Save changes permanently
        db.session.commit()

        session.clear()

        flash(
            f"{group_name} deleted successfully!",
            "success"
        )

        return redirect(url_for("start"))

    except Exception as e:
        db.session.rollback()
        print("DELETE GROUP ERROR:", e)

        flash("Group could not be deleted!", "error")
        return redirect(url_for("admin_dashboard"))


# ---------------- HOME PAGE ----------------

@app.route("/grp_home")
def home():
    return render_template("index.html")


# ---------------- MEMBER LOGIN ----------------


@app.route("/login/<int:member_id>", methods=["GET", "POST"])
def login(member_id):

    member = User.query.get_or_404(member_id)

    # Check Group Access Verification
    verified_group_id = session.get("verified_group_id")

    if not verified_group_id or member.group_id != verified_group_id:
        flash("Please verify your Group Access Password first!")
        return redirect(url_for("choose_group"))

    if request.method == "POST":

        password = request.form.get(
            "member_password", ""
        )

        if check_password_hash(
            member.password,
            password
        ):

            session.clear()

            session["user_id"] = member.id
            session["username"] = member.name
            session["group_id"] = member.group_id

            flash("Welcome to Friendship Katta!")

            return redirect(url_for("friends"))

        flash("Invalid member password!")

    return redirect(url_for("member_login_page"))


# ---------------- LOGOUT ----------------

@app.route("/logout")
def logout():

    session.clear()

    flash("You have logged out.")

    return redirect(url_for("home"))


# ---------------- DATABASE MEDIA DELIVERY ----------------

@app.route("/media/group/<int:group_id>")
def group_media(group_id):
    group = db.session.get(Our_group, group_id)
    if not group:
        abort(404)
    if group.group_photo_data:
        return send_file(
            BytesIO(group.group_photo_data),
            mimetype=group.group_photo_mime or "application/octet-stream",
            max_age=3600
        )
    # Backward compatibility for old records that still point to a local file.
    if group.group_photo:
        return redirect(url_for("static", filename=group.group_photo))
    abort(404)


@app.route("/media/member/<int:member_id>")
def member_media(member_id):
    member = db.session.get(User, member_id)
    if not member:
        abort(404)

    # Member photos are visible only after group verification/login or to that group's admin.
    verified_group_id = session.get("verified_group_id")
    logged_group_id = session.get("group_id")
    admin_id = session.get("admin_id")
    admin = db.session.get(User, admin_id) if admin_id else None
    allowed = (
        verified_group_id == member.group_id or
        logged_group_id == member.group_id or
        (admin is not None and admin.role == "admin" and admin.group_id == member.group_id)
    )
    if not allowed:
        abort(403)

    if member.photo_data:
        return send_file(
            BytesIO(member.photo_data),
            mimetype=member.photo_mime or "application/octet-stream",
            max_age=3600
        )
    if member.photo:
        return redirect(url_for("static", filename=member.photo))
    abort(404)


@app.route("/media/memory/<int:memory_id>")
@login_required
def memory_media(memory_id):
    memory = db.session.get(Memory, memory_id)
    if not memory:
        abort(404)
    if memory.file_data:
        return send_file(
            BytesIO(memory.file_data),
            mimetype=memory.mime_type or "application/octet-stream",
            conditional=True
        )
    # Backward compatibility for records created before database media storage.
    if memory.filename:
        return redirect(url_for("static", filename="uploads/" + memory.filename))
    abort(404)


# ---------------- FRIENDS GALLERY ----------------

@app.route("/friends")
@login_required
def friends():

    group_id = session.get("group_id")

    all_friends = User.query.filter_by(
        group_id=group_id
    ).order_by(User.id).all()

    return render_template(
        "friends.html",
        friends=all_friends
    )


# ---------------- INDIVIDUAL FRIEND PAGE ----------------

@app.route("/friend/<int:friend_id>", methods=["GET", "POST"])
@login_required
def friend_detail(friend_id):

    friend = User.query.filter_by(
        id=friend_id,
        group_id=session.get("group_id")
    ).first_or_404()

    if request.method == "POST":

        message = request.form.get(
            "message", ""
        ).strip()

        if message:

            comment = MemberComment(
                member_id=friend.id,
                user_id=session["user_id"],
                message=message
            )

            db.session.add(comment)
            db.session.commit()

            flash("Your comment has been added!")

        return redirect(
            url_for(
                "friend_detail",
                friend_id=friend.id
            )
        )

    comments = (
        MemberComment.query
        .filter_by(member_id=friend.id)
        .order_by(MemberComment.id.desc())
        .all()
    )

    return render_template(
        "friend_detail.html",
        friend=friend,
        comments=comments
    )


# ---------------- DELETE COMMENT ----------------

@app.route("/delete-comment/<int:comment_id>", methods=["POST"])
@login_required
def delete_comment(comment_id):

    comment = MemberComment.query.get_or_404(comment_id)

    if comment.member.group_id != session.get("group_id"):
        flash("Unauthorized action!", "error")
        return redirect(url_for("friends"))

    if comment.user_id != session.get("user_id"):
        flash(
            "You can delete only your own comments!",
            "error"
        )

        return redirect(
            url_for(
                "friend_detail",
                friend_id=comment.member_id
            )
        )

    member_id = comment.member_id

    try:

        db.session.delete(comment)
        db.session.commit()

        flash(
            "Comment deleted successfully! ❤️",
            "success"
        )

    except Exception:

        db.session.rollback()
        app.logger.exception("Delete comment failed")

        flash("Could not delete comment.", "error")

    return redirect(
        url_for(
            "friend_detail",
            friend_id=member_id
        )
    )


# ---------------- OUR MEMORIES PAGE ----------------

@app.route("/memories")
@login_required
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
@login_required
def upload_memory():

    file = request.files.get("file")

    caption = request.form.get(
        "caption", ""
    ).strip()

    uploader = session.get(
        "username", "A Friend"
    )

    if not file or not file.filename:
        flash("Please select a photo or video.")
        return redirect(url_for("memories"))

    original_name = secure_filename(file.filename)

    if not original_name or "." not in original_name:
        flash("Invalid file name.")
        return redirect(url_for("memories"))

    if not allowed_file(original_name):
        flash(
            "File type not allowed. Please select a valid image or video."
        )
        return redirect(url_for("memories"))

    extension = original_name.rsplit(".", 1)[1].lower()

    new_filename = f"{uuid.uuid4().hex}.{extension}"

    upload_folder = app.config["UPLOAD_FOLDER"]

    os.makedirs(upload_folder, exist_ok=True)

    file_path = os.path.join(
        upload_folder,
        new_filename
    )

    try:

        file.save(file_path)

        if extension in VIDEO_EXTENSIONS:
            file_type = "video"
        else:
            file_type = "image"

        with open(file_path, "rb") as uploaded_file:
            file_data = uploaded_file.read()

        mime_type = (
            file.mimetype or
            ("video/mp4" if extension == "mp4" else
             "video/webm" if extension == "webm" else
             "video/quicktime" if extension == "mov" else
             "image/jpeg" if extension in ("jpg", "jpeg") else
             f"image/{extension}")
        )

        memory = Memory(
            filename=new_filename,
            file_data=file_data,
            mime_type=mime_type,
            file_type=file_type,
            caption=caption[:300],
            uploader=uploader[:100],
            uploader_id=session["user_id"]
        )

        db.session.add(memory)
        db.session.commit()

        flash(
            "Your memory has been uploaded successfully! ❤️"
        )

    except Exception:

        db.session.rollback()

        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                app.logger.exception(
                    "Could not remove failed memory upload"
                )

        app.logger.exception("MEMORY UPLOAD FAILED")

        flash(
            "Memory upload failed. Please check Render Logs."
        )

    return redirect(url_for("memories"))

# ---------------- DELETE OWN MEMORY ----------------

@app.route("/delete-memory/<int:memory_id>", methods=["POST"])
@login_required
def delete_memory(memory_id):

    memory = db.session.get(Memory, memory_id)

    if not memory:
        flash("Memory not found!", "error")
        return redirect(url_for("memories"))

    # Only the person who uploaded it can delete it.
    if memory.uploader_id != session.get("user_id"):
        flash(
            "You can delete only your own memories!",
            "error"
        )
        return redirect(url_for("memories"))

    try:
        db.session.delete(memory)
        db.session.commit()

        flash(
            "Your memory deleted successfully! ❤️",
            "success"
        )

    except Exception:
        db.session.rollback()
        app.logger.exception("Delete memory failed")

        flash(
            "Could not delete memory.",
            "error"
        )

    return redirect(url_for("memories"))


# ---------------- FILE SIZE ERROR ----------------

@app.errorhandler(413)
def file_too_large(error):

    flash(
        "File is too large. Maximum upload size is 100 MB.",
        "error"
    )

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
        ("Vaishu", "vaishu.jpg"),
        ("Arjun", "arjun.png")
    ]

    for index, (name, photo) in enumerate(
        friends_data,
        start=1
    ):

        friend = db.session.get(
            Friend,
            index
        )

        if friend is None:

            friend = Friend(
                id=index,
                name=name,
                image="friends/" + photo
            )

            db.session.add(friend)

        else:

            friend.name = name
            friend.image = "friends/" + photo

    db.session.commit()


def migrate_database():
    """Add media columns safely to existing SQLite/PostgreSQL databases."""
    additions = {
        "our_group": {
            "group_access_password": "VARCHAR(255)",
            "group_photo_data": "BYTEA" if db.engine.dialect.name == "postgresql" else "BLOB",
            "group_photo_mime": "VARCHAR(100)",
        },
        "user": {
            "photo_data": "BYTEA" if db.engine.dialect.name == "postgresql" else "BLOB",
            "photo_mime": "VARCHAR(100)",
        },
        "memory": {
            "file_data": "BYTEA" if db.engine.dialect.name == "postgresql" else "BLOB",
            "mime_type": "VARCHAR(100)",
            "uploader_id": "INTEGER",
        },
    }

    inspector = db.inspect(db.engine)
    existing_tables = set(inspector.get_table_names())

    for table_name, columns_to_add in additions.items():
        if table_name not in existing_tables:
            continue
        existing_columns = {
            column["name"]
            for column in inspector.get_columns(table_name)
        }
        for column_name, sql_type in columns_to_add.items():
            if column_name not in existing_columns:
                db.session.execute(
                    db.text(
                        f'ALTER TABLE "{table_name}" '
                        f"ADD COLUMN {column_name} {sql_type}"
                    )
                )
    db.session.commit()


with app.app_context():
    initialize_database()
    migrate_database()


# ---------------- RUN APPLICATION ----------------

if __name__ == "__main__":
    app.run(debug=True)
