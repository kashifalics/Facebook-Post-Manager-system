from datetime import datetime
from .db import db

class ScheduledPostBatch(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    total_selected_pages = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ScheduledPost(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    batch_id = db.Column(db.Integer, db.ForeignKey('scheduled_post_batch.id'), nullable=True)
    page_id = db.Column(db.String(64), nullable=False)
    text = db.Column(db.Text, nullable=False)
    media_type = db.Column(db.String(20))
    media_filename = db.Column(db.String(255))
    status = db.Column(db.String(20), default='posted')
    error_message = db.Column(db.Text, nullable=True)
    comment_text = db.Column(db.Text, nullable=True)  # Comment text to add to the post
    comment_id = db.Column(db.String(64), nullable=True)  # Facebook comment ID if comment was added
    comment_status = db.Column(db.String(20), default='none')  # none, posted, failed
    comment_error = db.Column(db.Text, nullable=True)  # Error message if comment failed
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class PageAddress(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.String(64), unique=True, nullable=False)
    page_name = db.Column(db.String(255), nullable=False)
    address = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

