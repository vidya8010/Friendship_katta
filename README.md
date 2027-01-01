# Friendship_katta
It's friendship website where all friend share their memories when they are together...


## Neon media-storage update

New group photos, member photos, and Memories photos/videos are now stored as binary data in the database, with MIME types recorded for delivery through Flask media routes. Existing database rows are preserved; the app adds the required nullable columns on startup.

Before deploying:
1. Back up your Neon database.
2. Keep `DATABASE_URL` and a strong `SECRET_KEY` in Render Environment Variables.
3. Deploy the updated `app.py` and templates together.
4. Test creating a group, adding a member, changing the group photo, and uploading/viewing an image and video.

Important: media files that existed only on Render's old local `static/uploads` filesystem are not included in this ZIP and cannot be recovered by this update. Existing records with old filenames use a compatibility fallback if those files still exist. Newly uploaded media is stored in Neon.

Neon free-plan storage and data-transfer limits apply. Large videos can consume database storage and transfer quickly.
